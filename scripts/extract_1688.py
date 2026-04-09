#!/usr/bin/env python3
"""
Extract 1688 same-style products from Miaoshou ERP for Shopee products.
Uses CDP WebSocket + React fiber traversal + DOM events for reliable dropdown triggering.
Opens 1688 pages in new tabs to keep main search page intact.
"""
import asyncio, json, websockets, urllib.request, time, os, argparse

CDP_PORT = 18800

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

def get_main_tab():
    with urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/list') as resp:
        targets = json.loads(resp.read())
    for t in targets:
        if t['type'] == 'page' and 'erp.91miaoshou.com' in t.get('url', ''):
            return t['id']
    return None

def close_extra_tabs(main_tab):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/list') as resp:
            targets = json.loads(resp.read())
        for t in targets:
            if t['type'] == 'page' and t['id'] != main_tab:
                try: urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/close/{t["id"]}')
                except: pass
    except: pass

async def setup_shopee_page(ws, keyword, site_index=1):
    """Navigate to Shopee search, select site, search keyword."""
    await cdp_eval(ws, 'window.location.href = "/common_collect_box/selecting_products_shopee";')
    await asyncio.sleep(5)
    await cdp_eval(ws, f'''
    (function() {{
        var items = document.querySelectorAll("[data-v-83279dca].pro-text-item");
        if (items.length > {site_index}) items[{site_index}].click();
    }})()
    ''')
    await asyncio.sleep(2)
    kw_escaped = keyword.replace('\\', '\\\\').replace('"', '\\"')
    await cdp_eval(ws, f'''
    (function() {{
        var input = document.querySelector('input[placeholder=""]');
        if (input) {{
            input.focus();
            document.execCommand('selectAll');
            document.execCommand('insertText', false, "{kw_escaped}");
            input.dispatchEvent(new Event('input', {{bubbles: true}}));
        }}
    }})()
    ''')
    await asyncio.sleep(0.5)
    await cdp_eval(ws, '''
    (function() {
        var btns = document.querySelectorAll('button');
        for (var b of btns) { if (b.textContent.trim() === '搜索') { b.click(); return; } }
    })()
    ''')
    await asyncio.sleep(8)
    # Intercept window.open globally
    await cdp_eval(ws, 'window.__capturedUrl = null; window.open = function(url) { window.__capturedUrl = url; return null; };')

async def click_find_1688(ws, row_index):
    """
    Trigger 找同款→1688同款 via DOM events (NOT CDP mouse events).
    Returns captured URL or None.

    CRITICAL: Must use DOM mouseenter/mouseover to trigger jx-dropdown,
    and DOM click() on the popper's 1688同款 li element.
    CDP Input.dispatchMouseEvent does NOT work — Miaoshou's dropdown
    component only listens for DOM-level mouse events.
    """
    # Reset captured URL
    await cdp_eval(ws, 'window.__capturedUrl = null;')
    await asyncio.sleep(0.3)

    # Dispatch mouseenter/mouseover on the 找同款 button
    btn_found = await cdp_eval(ws, f"""
    (function() {{
        var rows = document.querySelectorAll('table tbody tr');
        var btns = rows[{row_index}].querySelectorAll('button');
        for (var b of btns) {{
            if (b.innerText.trim() === '找同款' && b.getAttribute('aria-haspopup') === 'menu') {{
                b.dispatchEvent(new MouseEvent('mouseenter', {{bubbles: true}}));
                b.dispatchEvent(new MouseEvent('mouseover', {{bubbles: true}}));
                return true;
            }}
        }}
        return false;
    }})()
    """)
    if not btn_found:
        return None
    await asyncio.sleep(1)

    # Click 1688同款 via DOM click on visible popper
    clicked = await cdp_eval(ws, """
    (function() {
        var p = document.querySelectorAll('.jx-dropdown__popper');
        for (var i = 0; i < p.length; i++) {
            if (getComputedStyle(p[i]).display !== 'none') {
                var items = p[i].querySelectorAll('li');
                for (var it of items) {
                    if (it.innerText.trim() === '1688同款') { it.click(); return true; }
                }
            }
        }
        return false;
    })()
    """)
    if not clicked:
        return None
    await asyncio.sleep(1)

    return await cdp_eval(ws, 'window.__capturedUrl')

async def open_1688_tab(ws, url):
    """Open URL in new tab via CDP Target.createTarget. Returns (tab_id, iframe_id)."""
    full_url = 'https://erp.91miaoshou.com' + url if url.startswith('/') else url
    await ws.send(json.dumps({'id': 1, 'method': 'Target.createTarget',
        'params': {'url': full_url, 'newWindow': False}}))
    resp = json.loads(await ws.recv())
    new_tab = resp.get('result', {}).get('targetId')
    if not new_tab:
        return None, None
    await asyncio.sleep(5)
    iframe_id = get_iframe_id(timeout=10)
    return new_tab, iframe_id

def close_tab(tab_id):
    if tab_id:
        try: urllib.request.urlopen(f'http://127.0.0.1:{CDP_PORT}/json/close/{tab_id}')
        except: pass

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
                                itemId: v.itemId, title: v.title || '', price: v.itemPrice, image: v.imageUrl,
                                link: 'https://detail.1688.com/offer/' + v.itemId + '.html', supplier: pInfo.companyName || '',
                                isFactory: (v.offerTags || []).some(function(t) { return t.includes('源头工厂'); }),
                                salesNum: v.salesNum || 0, minOrder: minOrder ? minOrder.value : '',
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

    tab = args.shopee_tab
    close_extra_tabs(tab)

    async with websockets.connect(f'ws://127.0.0.1:{CDP_PORT}/devtools/page/{tab}') as ws:
        print(f"Setting up Shopee search: {args.keyword}")
        await setup_shopee_page(ws, args.keyword, args.site_index)

        all_results = []
        for idx in range(args.products):
            print(f"\n{'='*50}")
            print(f"Product #{idx + 1}")

            url = await click_find_1688(ws, idx)
            if not url:
                print("  ❌ Failed to trigger 找同款")
                all_results.append({"rank": idx+1, "1688_matches": []})
                continue

            new_tab, iframe_id = await open_1688_tab(ws, url)
            if not iframe_id:
                print("  ❌ No iframe found")
                all_results.append({"rank": idx+1, "1688_matches": []})
                close_tab(new_tab)
                close_extra_tabs(tab)
                continue

            print(f"  ✅ iframe: {iframe_id[:12]}")
            products = await extract_from_iframe(iframe_id)
            relevant = [p for p in products if any(k in p.get('title','') for k in args.filter_keywords)]
            relevant.sort(key=lambda x: (10000 if x.get('isFactory') else 0) + int(x.get('salesNum', 0) or 0), reverse=True)
            top = relevant[:args.top_n]

            all_results.append({"rank": idx+1, "1688_matches": top})
            print(f"  Total: {len(products)}, Relevant: {len(relevant)}, Top {args.top_n}:")
            for j, m in enumerate(top):
                f = "🏭" if m['isFactory'] else "  "
                print(f"    {j+1}. ¥{m['price']} | sales:{m['salesNum']} | {f} | {m['title'][:40]}")
                print(f"       🔗 {m['link']}")

            # Cleanup: close new tab and any extra tabs
            close_tab(new_tab)
            close_extra_tabs(tab)

    with open(args.output, 'w') as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"\n✅ Saved to {args.output}")

if __name__ == '__main__':
    asyncio.run(main())
