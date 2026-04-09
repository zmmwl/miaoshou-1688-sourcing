#!/usr/bin/env python3
"""
Extract 1688 same-style products from Miaoshou ERP for Shopee products.
Uses CDP WebSocket + React fiber traversal + Input.dispatchMouseEvent for accurate row targeting.
"""
import asyncio, json, websockets, urllib.request, time, os, argparse

CDP_PORT = 18800

async def cdp_mouse(ws, x, y, action='click'):
    """Simulate real mouse events via CDP Input domain."""
    events = []
    if action in ('move', 'click'):
        events.append(('mouseMoved', {}))
    if action == 'click':
        events.append(('mousePressed', {'button': 'left', 'clickCount': 1}))
        events.append(('mouseReleased', {'button': 'left', 'clickCount': 1}))
    for evt_type, extra in events:
        params = {'type': evt_type, 'x': x, 'y': y}
        params.update(extra)
        await ws.send(json.dumps({'id': 1, 'method': 'Input.dispatchMouseEvent', 'params': params}))
        await ws.recv()

async def cdp_eval(ws, expr):
    await ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate',
        'params': {'expression': expr, 'returnByValue': True}}))
    resp = json.loads(await ws.recv())
    r = resp.get('result', {}).get('result', {})
    if r.get('type') == 'undefined': return None
    return r.get('value')

def get_iframe_id(timeout=12):
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/list') as resp:
                targets = json.loads(resp.read())
            for t in targets:
                if t.get('type') == 'iframe' and 'aibuy.1688.com' in t.get('url', ''):
                    return t['id']
        except: pass
        time.sleep(0.5)
    return None

def get_new_1688_page(timeout=8):
    """Check for a new page tab that opened with 1688/cross_pallet content."""
    start = time.time()
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/list') as resp:
                targets = json.loads(resp.read())
            for t in targets:
                url = t.get('url', '')
                if t['type'] == 'page' and 'cross_pallet/1688' in url:
                    return t['id'], url
        except: pass
        time.sleep(0.5)
    return None, None

async def setup_shopee_page(ws, keyword, site_index=1):
    """Navigate to Shopee search, select site, search keyword."""
    await cdp_eval(ws, 'window.location.href = "/common_collect_box/selecting_products_shopee";')
    await asyncio.sleep(4)
    # Select site
    await cdp_eval(ws, f'''
    (function() {{
        var items = document.querySelectorAll("[data-v-83279dca].pro-text-item");
        if (items.length > {site_index}) items[{site_index}].click();
    }})()
    ''')
    await asyncio.sleep(2)
    # Type keyword using execCommand (works with Vue/React)
    kw_escaped = keyword.replace('\\', '\\\\').replace('"', '\\"')
    await cdp_eval(ws, f'''
    (function() {{
        var input = document.querySelector('input[placeholder=""]');
        if (input) {{
            input.focus();
            document.execCommand('selectAll');
            document.execCommand('insertText', false, "{kw_escaped}");
            input.dispatchEvent(new Event('input', {{bubbles: true}}));
            input.dispatchEvent(new Event('change', {{bubbles: true}}));
        }}
    }})()
    ''')
    await asyncio.sleep(0.5)
    # Click search
    await cdp_eval(ws, '''
    (function() {
        var btns = document.querySelectorAll('button');
        for (var b of btns) { if (b.textContent.trim() === '搜索') { b.click(); return; } }
    })()
    ''')
    await asyncio.sleep(6)

async def click_find_1688(ws, row_index):
    """
    Click 找同款→1688同款 on a specific table row using CDP mouse events.
    CRITICAL: DOM .click() doesn't work correctly because all rows share one
    jx-dropdown popper — .click() always triggers the last row's popper.
    Must use Input.dispatchMouseEvent to simulate real mouse movement.
    """
    # Get button coords for target row
    btn_coords = await cdp_eval(ws, f"""
    (function() {{
        var rows = document.querySelectorAll('table tbody tr');
        var btns = rows[{row_index}].querySelectorAll('button');
        for (var b of btns) {{
            if (b.innerText.trim() === '找同款' && b.getAttribute('aria-haspopup') === 'menu') {{
                var r = b.getBoundingClientRect();
                return JSON.stringify([r.x + r.width/2, r.y + r.height/2]);
            }}
        }}
        return null;
    }})()
    """)
    if not btn_coords:
        return False
    bx, by = json.loads(btn_coords)

    # Hover on button to open dropdown
    await cdp_mouse(ws, bx, by, 'move')
    await asyncio.sleep(1)

    # Get 1688同款 item coords from visible popper
    item_coords = await cdp_eval(ws, """
    (function() {
        var poppers = document.querySelectorAll('.jx-dropdown__popper');
        for (var i = 0; i < poppers.length; i++) {
            var s = getComputedStyle(poppers[i]);
            if (s.display !== 'none' && poppers[i].innerText.includes('1688')) {
                var items = poppers[i].querySelectorAll('li, .jx-dropdown__item');
                for (var item of items) {
                    if (item.innerText.trim() === '1688同款') {
                        var r = item.getBoundingClientRect();
                        return JSON.stringify([r.x + r.width/2, r.y + r.height/2]);
                    }
                }
            }
        }
        return null;
    })()
    """)
    if not item_coords:
        return False
    ix, iy = json.loads(item_coords)

    # Hover and click 1688同款
    await cdp_mouse(ws, ix, iy, 'move')
    await asyncio.sleep(0.5)
    await cdp_mouse(ws, ix, iy, 'click')
    await asyncio.sleep(5)

    # Check if a new page opened or iframe appeared
    page_id, page_url = get_new_1688_page(timeout=5)
    if page_id:
        # Navigate main tab to same URL (same-tab workaround for popup blocker)
        await cdp_eval(ws, f'window.location.href = "{page_url}";')
        await asyncio.sleep(5)
        return True

    # Check for iframe (popup might have been blocked but iframe loaded)
    iframe_id = get_iframe_id(timeout=5)
    return iframe_id is not None

async def extract_from_iframe(iframe_id, sort_by_sales=True):
    """Extract 1688 products from iframe via React fiber."""
    async with websockets.connect(f'ws://127.0.0.1:{CDP_PORT}/devtools/page/{iframe_id}') as ws:
        await asyncio.sleep(2)
        if sort_by_sales:
            await cdp_eval(ws, '''
            (function() {
                var items = document.querySelectorAll('span, div, p, a');
                for (var s of items) {
                    if (s.textContent.trim() === '按销量排序' && s.offsetParent !== null) { s.click(); return; }
                }
            })()
            ''')
            await asyncio.sleep(3)
        result = await cdp_eval(ws, '''
        (function() {
            var divs = document.querySelectorAll('.infoItemContent--j0dSVMG8');
            if (!divs.length) return JSON.stringify([]);
            var fiberKey = Object.keys(divs[0]).find(k => k.startsWith('__reactFiber'));
            var products = [];
            for (var d = 0; d < divs.length; d++) {
                var fiber = divs[d][fiberKey];
                var current = fiber;
                for (var i = 0; i < 30 && current; i++) {
                    var props = current.memoizedProps || {};
                    for (var pk in props) {
                        var v = props[pk];
                        if (v && typeof v === 'object' && !Array.isArray(v) && v.itemId) {
                            var pInfo = v.providerInfo || {};
                            var pInfos = v.purchaseInfos || [];
                            var minOrder = pInfos.find(function(p) { return p.label === '起批量'; });
                            products.push({
                                itemId: v.itemId,
                                title: v.title || '',
                                price: v.itemPrice,
                                image: v.imageUrl,
                                link: 'https://detail.1688.com/offer/' + v.itemId + '.html',
                                supplier: pInfo.companyName || '',
                                isFactory: (v.offerTags || []).some(function(t) { return t.includes('源头工厂'); }),
                                salesNum: v.salesNum || 0,
                                minOrder: minOrder ? minOrder.value : '',
                                minOrderQty: minOrder ? minOrder.originValue : 0,
                            });
                            break;
                        }
                    }
                    if (products.length > d) break;
                    current = current.return;
                }
            }
            return JSON.stringify(products);
        })()
        ''')
        return json.loads(result) if result else []

async def main():
    parser = argparse.ArgumentParser(description='Extract 1688 same-style from Miaoshou ERP')
    parser.add_argument('--shopee-tab', required=True, help='CDP tab ID of Shopee search page')
    parser.add_argument('--keyword', default='耳環 無耳洞', help='Shopee search keyword')
    parser.add_argument('--site-index', type=int, default=1, help='Site index (1=Taiwan)')
    parser.add_argument('--products', type=int, default=5, help='Number of products to process')
    parser.add_argument('--filter-keywords', nargs='+', default=['耳夹','耳环','耳钉','耳扣','耳饰','无耳洞','夹式'],
                        help='Keywords to filter relevant 1688 products')
    parser.add_argument('--top-n', type=int, default=3, help='Top N matches per product')
    parser.add_argument('--output', default='shopee_1688_results.json', help='Output JSON path')
    args = parser.parse_args()

    async with websockets.connect(f'ws://127.0.0.1:{CDP_PORT}/devtools/page/{args.shopee_tab}') as ws:
        print(f"Setting up Shopee search: {args.keyword}")
        await setup_shopee_page(ws, args.keyword, args.site_index)

        all_results = []
        for idx in range(args.products):
            print(f"\n{'='*50}")
            print(f"Product #{idx + 1}")

            success = await click_find_1688(ws, idx)
            if not success:
                print("  ❌ Failed to open 1688同款")
                all_results.append({"rank": idx+1, "1688_matches": []})
                await setup_shopee_page(ws, args.keyword, args.site_index)
                continue

            iframe_id = get_iframe_id(timeout=12)
            if not iframe_id:
                print("  ❌ No iframe found")
                all_results.append({"rank": idx+1, "1688_matches": []})
                await setup_shopee_page(ws, args.keyword, args.site_index)
                continue

            print(f"  ✅ iframe: {iframe_id[:12]}")
            products = await extract_from_iframe(iframe_id)
            relevant = [p for p in products if any(k in p.get('title','') for k in args.filter_keywords)]
            relevant.sort(key=lambda x: int(x.get('salesNum', 0) or 0), reverse=True)
            top = relevant[:args.top_n]

            all_results.append({"rank": idx+1, "1688_matches": top})
            print(f"  Total: {len(products)}, Relevant: {len(relevant)}, Top {args.top_n}:")
            for j, m in enumerate(top):
                print(f"    {j+1}. ¥{m['price']} | sales:{m['salesNum']} | factory:{m['isFactory']} | {m['title'][:40]}")
                print(f"       🔗 {m['link']}")

            # Navigate back
            print("  Returning to Shopee page...")
            await setup_shopee_page(ws, args.keyword, args.site_index)

    with open(args.output, 'w') as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Saved to {args.output}")

if __name__ == '__main__':
    asyncio.run(main())
