# 双均线参数批量对比（pandas + 真实日线数据）

import argparse
import csv
import json
import os
import sys

# 复用 pandas_backtest 的单组回测能力
DRAFT_DIR = os.path.dirname(os.path.abspath(__file__))
if DRAFT_DIR not in sys.path:
    sys.path.insert(0, DRAFT_DIR)

import pandas_backtest  # noqa: E402

DEFAULT_CSV = os.path.join(os.path.dirname(DRAFT_DIR), "01-需求", "000001_2023_2024.csv")
DEFAULT_OUT = os.path.join(os.path.dirname(DRAFT_DIR), "03-结果")
DEFAULT_PAIRS = "5-10,5-20,10-20,10-30"


def parse_args():
    p = argparse.ArgumentParser(description="双均线参数批量对比（pandas）")
    p.add_argument("--csv", default=DEFAULT_CSV)
    p.add_argument("--cash", type=float, default=100000.0)
    p.add_argument("--pairs", default=DEFAULT_PAIRS)
    p.add_argument("--out", default=DEFAULT_OUT)
    a = p.parse_args()
    if not (a.cash > 0):
        print("错误：--cash 必须大于 0", flush=True)
        raise SystemExit(1)
    return a


def parse_pairs(pairs_str):
    pairs = []
    for token in pairs_str.split(","):
        token = token.strip()
        if not token:
            continue
        parts = token.split("-")
        if len(parts) != 2:
            print(f"警告：参数组合 '{token}' 格式非法，跳过", flush=True)
            continue
        try:
            short = int(parts[0])
            long = int(parts[1])
        except ValueError:
            print(f"警告：参数组合 '{token}' 非数字，跳过", flush=True)
            continue
        if short >= long:
            print(f"警告：{short}-{long} 短均线必须小于长均线，已跳过", flush=True)
            continue
        pairs.append((short, long))
    return pairs


def run_one(prices, short, long, cash, out_dir):
    data = pandas_backtest.run_backtest(prices, short, long, cash, os.path.basename(pandas_backtest.DEFAULT_CSV))
    pandas_backtest.write_csv_and_json(data, out_dir)
    pandas_backtest.write_html_report(data, out_dir)
    return data["metrics"]


def write_summary_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "短均线", "长均线", "最终总值", "总收益率", "年化收益率", "最大回撤", "最大回撤区间",
            "成交笔数", "完成回合", "盈利次数", "亏损次数", "平局次数", "胜率", "盈亏比", "报告",
        ])
        for r in rows:
            pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
            w.writerow([
                r["short"], r["long"], r["final_value"], r["total_return"], r["annual_return"],
                r["max_drawdown"], f"第{r['max_dd_start']}天 ~ 第{r['max_dd_end']}天",
                r["trade_count"], r["sell_count"], r["win_count"], r["loss_count"],
                r["draw_count"], r["win_rate"], pl, r["report"],
            ])


def pl_text(r):
    return "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])


def build_row_html(r, idx, highlight=""):
    pl = pl_text(r)
    return (
        f'<tr data-idx="{idx}"{highlight}>'
        f'<td class="center">{r["short"]}</td>'
        f'<td class="center">{r["long"]}</td>'
        f'<td class="right">{r["final_value"]:.2f}</td>'
        f'<td class="right">{r["total_return"]:.2f}%</td>'
        f'<td class="right">{r["annual_return"]:.2f}%</td>'
        f'<td class="right">{r["max_drawdown"]:.2f}%</td>'
        f'<td class="center">第{r["max_dd_start"]}天 ~ 第{r["max_dd_end"]}天</td>'
        f'<td class="center">{r["trade_count"]}</td>'
        f'<td class="center">{r["sell_count"]}</td>'
        f'<td class="center">{r["win_count"]}</td>'
        f'<td class="center">{r["loss_count"]}</td>'
        f'<td class="center">{r["draw_count"]}</td>'
        f'<td class="right">{r["win_rate"]:.2f}%</td>'
        f'<td class="right">{pl}</td>'
        f'<td class="center"><a href="{r["report"]}" target="_blank">查看报告</a></td>'
        f'</tr>'
    )


def write_summary_html(rows, path):
    raw_json = json.dumps(rows, ensure_ascii=False)

    def th(col, label, sortable, cls=""):
        if sortable:
            return (
                f'<th class="sortable {cls}" data-col="{col}">{label}'
                f'<span class="sort-icon" style="margin-left:6px;font-size:11px;color:#9ca3af;"></span></th>'
            )
        return f'<th class="{cls}">{label}</th>'

    header = (
        '<tr>'
        + th("short", "短均线", True, "center")
        + th("long", "长均线", True, "center")
        + th("final_value", "最终总值", True, "right")
        + th("total_return", "总收益率", True, "right")
        + th("annual_return", "年化收益率", True, "right")
        + th("max_drawdown", "最大回撤", True, "right")
        + th("max_dd_interval", "最大回撤区间", False, "center")
        + th("trade_count", "成交笔数", True, "center")
        + th("sell_count", "完成回合", True, "center")
        + th("win_count", "盈利次数", False, "center")
        + th("loss_count", "亏损次数", False, "center")
        + th("draw_count", "平局次数", False, "center")
        + th("win_rate", "胜率", True, "right")
        + th("profit_loss_ratio", "盈亏比", True, "right")
        + th("report", "报告", False, "center")
        + '</tr>'
    )

    body = ""

    script = r"""
<script>
const RAW_DATA = __RAW_DATA__;
const tbody = document.getElementById('tbody');
const resultCountEl = document.getElementById('resultCount');
let sortCol = null;
let sortAsc = true;

function cellSortKey(r, col) {
    const v = r[col];
    if (v === null || v === undefined) return { sortKey: null, isNA: true };
    if (typeof v === 'number') return { sortKey: v, isNA: false };
    if (typeof v === 'string') {
        if (v === '—（无亏损交易）' || v === '') return { sortKey: null, isNA: true };
        const m = v.replace(/%/g, '').match(/[-+]?\d*\.?\d+/);
        if (m) return { sortKey: parseFloat(m[0]), isNA: false };
        return { sortKey: v, isNA: false };
    }
    return { sortKey: null, isNA: true };
}

function setSortIcon(col, asc) {
    document.querySelectorAll('thead th.sortable').forEach(th => {
        th.querySelector('.sort-icon').textContent = '';
    });
    const th = document.querySelector('thead th.sortable[data-col="' + col + '"]');
    if (th) {
        th.querySelector('.sort-icon').textContent = asc ? ' ▲' : ' ▼';
    }
}

function filterIndices() {
    const win100 = document.getElementById('win100').checked;
    const ddThresh = document.getElementById('ddThresh').value;
    const thresh = ddThresh === '' ? null : parseFloat(ddThresh);
    const result = [];
    for (let i = 0; i < RAW_DATA.length; i++) {
        const r = RAW_DATA[i];
        if (win100 && r.win_rate !== 100) continue;
        if (thresh !== null && !isNaN(thresh) && r.max_drawdown > thresh) continue;
        result.push(i);
    }
    return result;
}

function sortIndices(indices, col, asc) {
    indices.sort((a, b) => {
        const va = cellSortKey(RAW_DATA[a], col);
        const vb = cellSortKey(RAW_DATA[b], col);
        if (va.isNA && vb.isNA) return 0;
        if (va.isNA) return 1;
        if (vb.isNA) return -1;
        if (va.sortKey < vb.sortKey) return asc ? -1 : 1;
        if (va.sortKey > vb.sortKey) return asc ? 1 : -1;
        return 0;
    });
    return indices;
}

function buildRowHTML(r, idx, highlight) {
    const pl = r.profit_loss_ratio === null ? '—（无亏损交易）' : String(r.profit_loss_ratio);
    const hl = highlight ? ' class="highlight"' : '';
    return (
        '<tr data-idx="' + idx + '"' + hl + '>' +
        '<td class="center">' + r.short + '</td>' +
        '<td class="center">' + r.long + '</td>' +
        '<td class="right">' + r.final_value.toFixed(2) + '</td>' +
        '<td class="right">' + r.total_return.toFixed(2) + '%</td>' +
        '<td class="right">' + r.annual_return.toFixed(2) + '%</td>' +
        '<td class="right">' + r.max_drawdown.toFixed(2) + '%</td>' +
        '<td class="center">第' + r.max_dd_start + '天 ~ 第' + r.max_dd_end + '天</td>' +
        '<td class="center">' + r.trade_count + '</td>' +
        '<td class="center">' + r.sell_count + '</td>' +
        '<td class="center">' + r.win_count + '</td>' +
        '<td class="center">' + r.loss_count + '</td>' +
        '<td class="center">' + r.draw_count + '</td>' +
        '<td class="right">' + r.win_rate.toFixed(2) + '%</td>' +
        '<td class="right">' + pl + '</td>' +
        '<td class="center"><a href="' + r.report + '" target="_blank">查看报告</a></td>' +
        '</tr>'
    );
}

function render(indices) {
    tbody.innerHTML = '';
    if (indices.length === 0) {
        const tr = document.createElement('tr');
        const td = document.createElement('td');
        td.colSpan = 15;
        td.className = 'center empty';
        td.textContent = '无符合条件数据';
        tr.appendChild(td);
        tbody.appendChild(tr);
        document.querySelectorAll('tr.highlight').forEach(tr => tr.classList.remove('highlight'));
        resultCountEl.textContent = '0';
        return;
    }
    const bestReturn = indices.reduce((a, b) => RAW_DATA[a].total_return > RAW_DATA[b].total_return ? a : b);
    const minDD = indices.reduce((a, b) => RAW_DATA[a].max_drawdown < RAW_DATA[b].max_drawdown ? a : b);
    let html = '';
    for (const idx of indices) {
        const r = RAW_DATA[idx];
        const highlight = (idx === bestReturn || idx === minDD) ? ' highlight' : '';
        html += buildRowHTML(r, idx, highlight);
    }
    tbody.innerHTML = html;
    resultCountEl.textContent = indices.length;
}

function applySort(col) {
    if (sortCol === col) {
        sortAsc = !sortAsc;
    } else {
        sortCol = col;
        sortAsc = true;
    }
    setSortIcon(col, sortAsc);
    const indices = sortIndices(filterIndices(), col, sortAsc);
    render(indices);
}

document.querySelectorAll('thead th.sortable').forEach(th => {
    th.addEventListener('click', function () {
        applySort(this.getAttribute('data-col'));
    });
});

document.getElementById('win100').addEventListener('change', function () {
    let indices = filterIndices();
    if (sortCol) {
        indices = sortIndices(indices, sortCol, sortAsc);
        setSortIcon(sortCol, sortAsc);
    }
    render(indices);
});

document.getElementById('ddThresh').addEventListener('input', function () {
    let indices = filterIndices();
    if (sortCol) {
        indices = sortIndices(indices, sortCol, sortAsc);
        setSortIcon(sortCol, sortAsc);
    }
    render(indices);
});

document.getElementById('btnReset').addEventListener('click', function () {
    document.getElementById('win100').checked = false;
    document.getElementById('ddThresh').value = '';
    sortCol = null;
    sortAsc = true;
    document.querySelectorAll('thead th.sortable .sort-icon').forEach(span => {
        span.textContent = '';
    });
    render(filterIndices());
});

// 初始渲染：无条件显示全部行
render(filterIndices());
</script>
"""
    script = script.replace("__RAW_DATA__", raw_json)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>双均线参数对比汇总 (pandas)</title>
<style>
  body {{ margin:0; font-family:"Segoe UI",Arial,sans-serif; background:#f5f7fa; color:#1f2937; }}
  .topbar {{ background:#fff; border-bottom:1px solid #e5e7eb; padding:10px 20px; font-size:13px; }}
  .container {{ max-width: 1100px; margin: 0 auto; padding: 24px; }}
  h1 {{ color:#1d4ed8; margin: 0 0 8px 0; }}
  .subtitle {{ color:#6b7280; font-size:13px; margin-bottom:20px; }}
  .controls {{ margin: 12px 0; display: flex; gap: 16px; flex-wrap: wrap; align-items: center; }}
  .controls label {{ font-size: 13px; color:#374151; display: flex; align-items: center; gap: 6px; cursor: pointer; }}
  .controls input[type="checkbox"] {{ width: 16px; height: 16px; }}
  .controls input[type="number"] {{ width: 90px; padding: 6px 8px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 13px; }}
  .controls button {{ padding: 6px 14px; border: 1px solid #d1d5db; background:#fff; border-radius: 6px; font-size: 13px; cursor: pointer; color:#374151; }}
  .controls button:hover {{ background:#f3f4f6; border-color:#9ca3af; }}
  .controls button.primary {{ background:#1d4ed8; color:#fff; border-color:#1d4ed8; }}
  .controls button.primary:hover {{ background:#1e40af; }}
  .count {{ font-size: 13px; color:#6b7280; margin-left: auto; }}
  .tbl-wrap {{ background:#fff; border:1px solid #e5e7eb; border-radius:8px; overflow:auto; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ padding:10px 12px; border-bottom:1px solid #e5e7eb; }}
  th {{ background:#eef4ff; color:#1d4ed8; position:sticky; top:0; }}
  .sortable {{ cursor: pointer; user-select: none; }}
  .sortable:hover {{ background:#e2e8f0; }}
  .right {{ text-align:right; }}
  .center {{ text-align:center; }}
  .highlight {{ background:#fffbeb; }}
  .empty {{ color:#9ca3af; font-style: italic; }}
  .note {{ font-size:12px; color:#9ca3af; margin-top:12px; }}
</style>
</head>
<body>
<div class="topbar">
  <div><b>双均线参数对比汇总 (pandas)</b></div>
  <div>标的：000001_2023_2024.csv · 初始资金：100000 · 参数对比</div>
</div>
<div class="container">
  <div class="subtitle" id="resultCountText">共运行 {len(rows)} 组有效参数，已高亮收益最高与回撤最小的行</div>
  <div class="controls">
    <label><input type="checkbox" id="win100"> 只看胜率 100%</label>
    <label>最大回撤 ≤ <input type="number" id="ddThresh" step="0.01"> %</label>
    <button id="btnReset" type="button">重置</button>
    <div class="count" id="resultCount">{len(rows)}</div>
  </div>
  <div class="tbl-wrap">
    <table>
      <thead>{header}</thead>
      <tbody id="tbody"></tbody>
    </table>
  </div>
  <div class="note">说明：每组回测结果已分别写入 03-结果/pandas_batch_runs/MA{{short}}_MA{{long}}/ 目录，未覆盖根目录下单次报告。</div>
</div>
{script}
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    args = parse_args()
    prices = pandas_backtest.load_prices(args.csv)
    pairs = parse_pairs(args.pairs)
    if not pairs:
        print("错误：没有有效参数组合可运行", flush=True)
        raise SystemExit(1)

    os.makedirs(args.out, exist_ok=True)
    batch_root = os.path.join(args.out, "pandas_batch_runs")
    os.makedirs(batch_root, exist_ok=True)

    rows = []
    for short, long in pairs:
        run_dir = os.path.join(batch_root, f"MA{short}_MA{long}")
        try:
            m = run_one(prices, short, long, args.cash, run_dir)
        except SystemExit as e:
            print(f"警告：{short}-{long} 运行失败，已跳过：{e}", flush=True)
            continue
        rows.append({
            "short": short,
            "long": long,
            "final_value": m["final_value"],
            "total_return": m["total_return"],
            "annual_return": m["annual_return"],
            "max_drawdown": m["max_drawdown"],
            "max_dd_start": m["max_dd_start"],
            "max_dd_end": m["max_dd_end"],
            "trade_count": m["trade_count"],
            "sell_count": m["sell_count"],
            "win_count": m["win_count"],
            "loss_count": m["loss_count"],
            "draw_count": m["draw_count"],
            "win_rate": m["win_rate"],
            "profit_loss_ratio": m["profit_loss_ratio"],
            "report": f"pandas_batch_runs/MA{short}_MA{long}/backtest_report.html",
        })
        print(
            f"MA{short}/MA{long}: 总值 {m['final_value']:.2f} | 收益 {m['total_return']:.2f}% | "
            f"年化 {m['annual_return']:.2f}% | 回撤 {m['max_drawdown']:.2f}% | "
            f"笔数 {m['trade_count']} | 胜率 {m['win_rate']:.2f}%"
        )

    csv_path = os.path.join(args.out, "pandas参数对比汇总.csv")
    html_path = os.path.join(args.out, "pandas参数对比汇总.html")
    write_summary_csv(rows, csv_path)
    write_summary_html(rows, html_path)

    print("========== 参数对比汇总 ==========")
    for r in rows:
        pl = "—（无亏损交易）" if r["loss_count"] == 0 else str(r["profit_loss_ratio"])
        print(
            f"MA{r['short']}/MA{r['long']}: 总值 {r['final_value']:.2f} | 收益 {r['total_return']:.2f}% | "
            f"年化 {r['annual_return']:.2f}% | 回撤 {r['max_drawdown']:.2f}% (第{r['max_dd_start']}~{r['max_dd_end']}) | "
            f"笔数 {r['trade_count']} | 胜率 {r['win_rate']:.2f}% | 盈亏比 {pl}"
        )
    print(f"汇总CSV: {csv_path}")
    print(f"汇总HTML: {html_path}")
    print("==============================")


if __name__ == "__main__":
    main()
