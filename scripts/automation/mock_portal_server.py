"""
The real portal doesn't exist anymore (checked -- all the recorded ports are
unreachable), so this is a small local stand-in built from what we actually
saw in the screenshots and OCR text: same table layout, same status badges
(未処理 / 登録済み), same basic navigation.

This isn't meant to be a perfect clone -- it's just faithful enough that the
automation engine has something real to click against and we can prove the
approach works end to end. If given real access later, only the engine's
config (selectors, base URL) should need to change, not its logic.

Run this, then point the automation engine at http://127.0.0.1:5000/#/<route>.

    python3 scripts/mock_portal_server.py
"""

from flask import Flask, jsonify, request

app = Flask(__name__)

# a small in-memory "database" per process, seeded with a handful of
# realistic-looking pending items based on the real field patterns we saw
DATA = {
    "payroll-items": [
    {"id": "P4-07054374-001", "employee_id": "E2006", "name": "菊池 理恵", "change_type": "役職手当廃止", "amount": "6271", "status": "未処理", "flag": "定常"},
    {"id": "P4-07054374-002", "employee_id": "E2001", "name": "青木 拓也", "change_type": "役職手当新設", "amount": "10804", "status": "未処理", "flag": "定常"},
    {"id": "P4-07054374-003", "employee_id": "E2012", "name": "竹内 彩子", "change_type": "昇給", "amount": "15507", "status": "未処理", "flag": "定常"},
    {"id": "P4-07054374-004", "employee_id": "E2009", "name": "坂本 裕二", "change_type": "扶養控除変更", "amount": "0", "status": "未処理", "flag": "定常"},
    {"id": "P4-07054374-005", "employee_id": "E2005", "name": "岡田 智也", "change_type": "残業手当調整", "amount": "10650", "status": "未処理", "flag": "調整"},
    ],
    "inventory-adjustments": [
        {"id": "BATCH-W6", "employee_id": "-", "name": "モーターユニットF", "change_type": "返品入庫", "amount": "198", "status": "未処理","flag": "定常"},
        {"id": "BATCH-W3", "employee_id": "-", "name": "センサーケーブルC", "change_type": "定期補充", "amount": "-26", "status": "未処理","flag": "定常"},
    ],
    "leave-requests": [
        {"id": "LV-000123", "employee_id": "E2044", "name": "田中 太郎", "change_type": "有給休暇", "amount": "3", "status": "未処理","flag": "定常"},
    ],
    "purchase-orders": [
        {"id": "PO-000456", "employee_id": "-", "name": "梱包材料", "change_type": "スポット発注", "amount": "161820", "status": "未処理","flag": "定常"},
    ],
    "it-requests": [
        {"id": "IT-000789", "employee_id": "-", "name": "清水 祥平", "change_type": "システム権限申請", "amount": "-", "status": "未処理","flag": "定常"},
    ],
}

ROUTE_TITLES = {
    "payroll-items": "経費精算・給与変更",
    "inventory-adjustments": "在庫管理",
    "leave-requests": "勤怠・休暇申請",
    "purchase-orders": "発注管理",
    "it-requests": "IT申請",
}


@app.route("/")
def index():
    return "mock portal is running -- open /#/<route> in a browser"


@app.route("/#/<route>")
def route_page(route):
    # not actually reachable server-side since # is client-side, kept here
    # just so a plain GET to the base path doesn't 404 in a confusing way
    return index()


@app.route("/api/items/<route>")
def get_items(route):
    return jsonify(DATA.get(route, []))


@app.route("/api/items/<route>/<item_id>/process", methods=["POST"])
def process_item(route, item_id):
    items = DATA.get(route, [])
    for item in items:
        if item["id"] == item_id:
            item["status"] = "登録済み"
            return jsonify({"ok": True, "item": item})
    return jsonify({"ok": False, "error": "not found"}), 404


# a single static page that reads /api/items and renders the table + a
# process button per row -- this is what Playwright will actually see
PAGE_TEMPLATE = """
<!doctype html>
<html>
<head><meta charset="utf-8"><title>{title}</title></head>
<body>
  <h1 id="page-title">{title}</h1>
  <table id="items-table">
    <thead>
      <tr><th>管理ID</th><th>社員ID</th><th>氏名</th><th>種別</th><th>金額</th><th>区分</th><th>ステータス</th><th></th></tr>
    </thead>
    <tbody id="items-body"></tbody>
  </table>

  <script>
    const route = "{route}";

    async function loadItems() {{
      const res = await fetch(`/api/items/${{route}}`);
      const items = await res.json();
      const body = document.getElementById("items-body");
      body.innerHTML = "";
      for (const item of items) {{
        const row = document.createElement("tr");
        row.dataset.itemId = item.id;
        let actionHtml = "";
        if (item.status === "未処理") {{
          actionHtml = '<textarea class="input" id="pi-note-' + item.id + '" placeholder="処理内容・確認コメントを入力してください…"></textarea>' +
                       '<button class="btn success process-btn" id="btn-pi-ok-' + item.id + '" data-item-id="' + item.id + '">処理する</button>';
        }}

        row.innerHTML = `
          <td>${{item.id}}</td>
          <td>${{item.employee_id}}</td>
          <td>${{item.name}}</td>
          <td>${{item.change_type}}</td>
          <td>${{item.amount}}</td>
          <td class="flag">${{item.flag}}</td>
          <td class="status">${{item.status}}</td>
          <td>${{actionHtml}}</td>
        `;
        body.appendChild(row);
      }}
      document.querySelectorAll(".process-btn").forEach(btn => {{
        btn.addEventListener("click", async (e) => {{
          const id = e.target.dataset.itemId;
          await fetch(`/api/items/${{route}}/${{id}}/process`, {{ method: "POST" }});
          loadItems();
        }});
      }});
    }}

    loadItems();
  </script>
</body>
</html>
"""


@app.route("/pages/<route>")
def rendered_page(route):
    title = ROUTE_TITLES.get(route, route)
    return PAGE_TEMPLATE.format(title=title, route=route)


if __name__ == "__main__":
    app.run(port=5000, debug=True)
