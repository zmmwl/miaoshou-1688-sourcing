---
name: miaoshou-1688-sourcing
description: Find 1688 same-style suppliers for Shopee/e-commerce products via Miaoshou ERP (妙手ERP). Uses the "找同款 → 1688同款" image search feature to find matching suppliers on 1688 without directly scraping 1688 (avoids anti-bot/risk control). Extracts product data via CDP WebSocket from React fiber tree in the 1688 iframe. Use when: (1) finding 1688 equivalents for Shopee/TikTok/Temu products, (2) sourcing suppliers via Miaoshou ERP's cross-border sourcing tool, (3) building product comparison reports between e-commerce platforms and 1688. Triggers on phrases like "找1688同款", "1688选品", "妙手找同款", "1688货源", "sourcing from 1688", "find 1688 suppliers".
---

# Miaoshou ERP 1688 Sourcing

Find 1688 same-style suppliers via Miaoshou ERP's built-in image search.

## Prerequisites

- **Chrome** launched with remote debugging: `/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=18800 --user-data-dir=~/.chrome-debug`
- **Miaoshou ERP** logged in at `erp.91miaoshou.com`
- **Python packages**: `websockets` (`pip3 install websockets`), `openpyxl` (`pip3 install openpyxl`)

## Workflow

### 1. Navigate to Shopee product search page

```
openclaw browser --browser-profile openclaw open "https://erp.91miaoshou.com/common_collect_box/selecting_products_shopee"
```

Select target site (e.g. Taiwan = index 1 of `.pro-text-item`), search keywords.

### 2. Extract Shopee product data

Use CDP WebSocket to enumerate product cards. Capture: name, price, monthly/total sales, rating, store.

### 3. Get 1688 same-style results per product

**Strategy: open 1688 page in new tab, keep main tab on search results.**

For each product:
1. **Intercept `window.open`** — monkey-patch before clicking to capture the URL
2. **Trigger dropdown via DOM events** — `dispatchEvent(new MouseEvent('mouseenter/mouseover'))` on the 找同款 button
3. **Click 1688同款 via DOM** — `it.click()` on the visible popper's `li` element
4. **Open new tab via CDP** — `Target.createTarget` with the captured URL
5. **Extract from iframe** — connect to iframe in the new tab
6. **Close new tab** — main tab never leaves search results

This avoids the popup blocker entirely and keeps the search page intact for all 10+ products.

### 4. Extract 1688 product data from iframe

The 1688 iframe is a React app. Extract via **React fiber tree traversal**:

```javascript
var divs = document.querySelectorAll('.infoItemContent--j0dSVMG8');
var fiberKey = Object.keys(divs[0]).find(k => k.startsWith('__reactFiber'));
// Walk up fiber tree (up to 30 levels) to find props with itemId
```

**Available fields per product** (from `memoizedProps.item`):
- `itemId`, `title`, `itemPrice`, `imageUrl`
- `providerInfo.companyName` (supplier name)
- `offerTags` (contains "源头工厂" if factory)
- `purchaseInfos` (contains "起批量" with `originValue`)
- `salesNum` (90-day sales)
- Construct link: `https://detail.1688.com/offer/{itemId}.html`

**Sort by sales**: Click "按销量排序" in iframe before extraction.

### 5. Generate Excel report

Use `scripts/generate_excel.py` with the collected JSON data.

## Scripts

### `scripts/extract_1688.py`

Main extraction script. Connects to Miaoshou ERP via CDP, iterates through Shopee products, clicks "找同款 → 1688同款", extracts 1688 matches from iframe.

**Usage:**
```bash
python3 scripts/extract_1688.py --shopee-tab <TAB_ID> [--products N] [--output results.json]
```

**Parameters:**
- `--shopee-tab`: CDP tab ID of the Miaoshou Shopee search page
- `--products`: Number of products to process (default: 5)
- `--output`: Output JSON file path

**Output JSON format:**
```json
[{
  "rank": 1,
  "name": "Shopee product name",
  "price_twd": 39,
  "monthly_sales": 154,
  "1688_matches": [{
    "itemId": "...",
    "title": "...",
    "price": "25.50",
    "image": "https://...",
    "link": "https://detail.1688.com/offer/...",
    "supplier": "公司名",
    "isFactory": true,
    "salesNum": 2149,
    "minOrder": "1件起批"
  }]
}]
```

### `scripts/generate_excel.py`

Generates formatted Excel report from extraction JSON.

```bash
python3 scripts/generate_excel.py --input results.json --output report.xlsx
```

## Key Technical Details

### CDP Target Types

- **`type="page"`**: Regular browser tabs. Miaoshou pages are here.
- **`type="iframe"`**: Embedded iframes. 1688 results live here. Must use **direct CDP WebSocket**: `ws://127.0.0.1:{PORT}/devtools/page/{iframe_id}`

### Discovering iframe ID

```bash
curl http://127.0.0.1:{PORT}/json/list | python3 -m json.tool
# Filter: type=="iframe" && url contains "aibuy.1688.com"
```

### ✅ CRITICAL: Use DOM mouseenter/mouseover for dropdown

**Bug:** CDP `Input.dispatchMouseEvent` does NOT trigger Miaoshou's `jx-dropdown` component — it listens for DOM-level `mouseenter`/`mouseover` events, not CDP synthetic mouse events.

**Fix:** Dispatch DOM events directly on the button element:

```javascript
// Trigger dropdown on target row's 找同款 button
var rows = document.querySelectorAll('table tbody tr');
var btns = rows[rowIndex].querySelectorAll('button');
for (var b of btns) {
    if (b.innerText.trim() === '找同款' && b.getAttribute('aria-haspopup') === 'menu') {
        b.dispatchEvent(new MouseEvent('mouseenter', {bubbles: true}));
        b.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
    }
}
// Then click 1688同款 via DOM on the visible popper
var p = document.querySelectorAll('.jx-dropdown__popper');
for (var i=0;i<p.length;i++) {
    if (getComputedStyle(p[i]).display !== 'none') {
        var items = p[i].querySelectorAll('li');
        for (var it of items) {
            if (it.innerText.trim() === '1688同款') { it.click(); }
        }
    }
}
```

### ✅ CRITICAL: Use Target.createTarget for 1688 page

**Bug:** Navigating the main tab to the 1688 page (via `window.location.href`) destroys the search results. Also, `history.back()` doesn't reliably return to the search page.

**Fix:** Open the 1688 URL in a **new tab** via CDP, extract from its iframe, then close it. Main tab stays on search results the entire time.

```python
# Intercept window.open
await cdp_eval(ws, 'window.open = function(url) { window.__capturedUrl = url; return null; };')
# ... click 找同款 → 1688同款 ...
captured = await cdp_eval(ws, 'window.__capturedUrl')
# Open in new tab via CDP Target.createTarget
await ws.send(json.dumps({'id': 1, 'method': 'Target.createTarget',
    'params': {'url': 'https://erp.91miaoshou.com' + captured, 'newWindow': False}}))
# Extract from iframe in new tab, then close it
```

### Search Input: Use execCommand

**Bug:** `Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set` does not trigger Vue/React reactivity in Miaoshou. Use `document.execCommand('insertText')` instead:

```javascript
input.focus();
document.execCommand('selectAll');
document.execCommand('insertText', false, 'keyword');
input.dispatchEvent(new Event('input', {bubbles: true}));
```

### React Fiber Extraction Pattern

```javascript
function extractProducts() {
    var divs = document.querySelectorAll('.infoItemContent--j0dSVMG8');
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
                    products.push({ /* extract fields from v */ });
                    break;
                }
            }
            if (products.length > d) break;
            current = current.return;
        }
    }
    return products;
}
```

### Keyword Constraints

- Miaoshou search only works with **short single keywords** (e.g. "鲨鱼夹", "锁骨链")
- Multi-word searches like "鲨鱼夹 大肠圈 抓夹" return **0 results**
- Verified working keywords: 鲨鱼夹(16行), 锁骨链(14行), 戒指(20行), 手绳(19行), 胸针(20行), 耳環 無耳洞(20行)

## Limitations

- CSS selectors like `.infoItemContent--j0dSVMG8` may change with 1688 UI updates — if extraction returns empty, inspect the page for updated selectors
- Miaoshou's "1688同款" image search quality varies — some products return irrelevant matches
- Must use `--user-data-dir` when launching Chrome with `--remote-debugging-port` on macOS
- Shopee search results order may differ between sessions
