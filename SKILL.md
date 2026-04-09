---
name: miaoshou-1688-sourcing
description: Find 1688 same-style suppliers for Shopee/e-commerce products via Miaoshou ERP (妙手ERP). Uses the "找同款 → 1688同款" image search feature to find matching suppliers on 1688 without directly scraping 1688 (avoids anti-bot/risk control). Extracts product data via CDP WebSocket from React fiber tree in the 1688 iframe. Use when: (1) finding 1688 equivalents for Shopee/TikTok/Temu products, (2) sourcing suppliers via Miaoshou ERP's cross-border sourcing tool, (3) building product comparison reports between e-commerce platforms and 1688. Triggers on phrases like "找1688同款", "1688选品", "妙手找同款", "1688货源", "sourcing from 1688", "find 1688 suppliers".
---

# Miaoshou ERP 1688 Sourcing

Find 1688 same-style suppliers via Miaoshou ERP's built-in image search. Bypasses popup blockers by navigating in the same tab.

## Prerequisites

- **OpenClaw browser** running with `--browser-profile openclaw` on CDP port **18800**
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

**Critical: popup blocker workaround.** Miaoshou opens `window.open()` for the 1688 page, which Chrome blocks. Solution:

1. Intercept `window.open` to capture the URL
2. Navigate to that URL in the **same tab** via `window.location.href`
3. This loads the `alibaba_cross_hot_spots` page which embeds a 1688 iframe (`aibuy.1688.com`)

For each product:
- Click "找同款" button → dropdown appears with "1688同款"
- Click "1688同款" (captured URL via monkey-patched `window.open`)
- Navigate to captured URL in same tab
- Wait for iframe to appear in CDP targets (`type="iframe"`, URL contains `aibuy.1688.com`)

### 4. Extract 1688 product data from iframe

The 1688 iframe is a React app. Extract via **React fiber tree traversal**:

```javascript
// Product container selector (may change with 1688 UI updates)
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
- `repurchaseRate`, `compositeScore`
- Construct link: `https://detail.1688.com/offer/{itemId}.html`

**Sort by sales**: Click "按销量排序" in iframe before extraction.

### 5. Navigate back and repeat

After extraction, navigate back: `window.location.href = "/common_collect_box/selecting_products_shopee"`, re-select site, re-search, then process next product.

### 6. Generate Excel report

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
- **`type="iframe"`**: Embedded iframes. 1688 results live here. `openclaw browser` CLI cannot access these — must use **direct CDP WebSocket**: `ws://127.0.0.1:18800/devtools/page/{iframe_id}`

### Discovering iframe ID

```bash
curl http://127.0.0.1:18800/json/list | python3 -m json.tool
# Filter: type=="iframe" && url contains "aibuy.1688.com"
```

### ⚠️ CRITICAL: Use CDP Input.dispatchMouseEvent for clicks

**Bug:** All rows' "找同款" buttons share a single `jx-dropdown__popper` instance. Using DOM `.click()` always triggers the **last row's** popper — regardless of which button you click. This causes all products to return identical 1688 results.

**Fix:** Use `Input.dispatchMouseEvent` to simulate real mouse movement:

1. Get the target row's button `getBoundingClientRect()`
2. `Input.dispatchMouseEvent` type=`mouseMoved` to button coords → opens correct dropdown
3. Get the visible popper's "1688同款" item coords
4. `Input.dispatchMouseEvent` click on that item
5. If popup opens a new tab, get its URL via `/json/list`, then navigate main tab to same URL

```python
# Hover on target row's 找同款 button
await cdp_mouse(ws, btn_x, btn_y, 'move')
await asyncio.sleep(1)
# Click 1688同款 in the now-visible popper
await cdp_mouse(ws, item_x, item_y, 'click')
```

### Popup Blocker Workaround

If `window.open()` popup is blocked:
1. Check `/json/list` for a new page with `cross_pallet/1688` in URL
2. Navigate main tab to that URL: `window.location.href = newPageUrl`
3. Close the blocked popup tab via `/json/close/{tabId}`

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

## Limitations

- CSS selectors like `.infoItemContent--j0dSVMG8` may change with 1688 UI updates — if extraction returns empty, inspect the page for updated selectors
- Miaoshou's "1688同款" image search quality varies — some products return irrelevant matches
- The popup blocker workaround requires same-tab navigation, losing the original page state (must re-navigate back each time)
- Shopee search results order may differ between sessions
