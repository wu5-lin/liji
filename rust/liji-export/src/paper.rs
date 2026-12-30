use liji_report::Summary;
use serde_json::Value;
use std::{fmt::Write, io, path::Path};
fn escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}
fn number(v: Option<f64>) -> String {
    v.map(|x| format!("{x:.6}")).unwrap_or_else(|| "—".into())
}
pub fn report(dir: &Path, s: &Summary, fields: &[Value]) -> io::Result<()> {
    let mut html = String::from(
        r#"<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Liji · 颗粒分析报告</title><style>body{color:#173247;font:15px/1.65 system-ui,sans-serif;margin:4% auto;max-width:980px;padding:0 3%}header{border-top:6px solid #08776f;padding-top:18px}h1{margin:4px 0}b,h2,a{color:#08776f}table{font-size:13px;border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:8px;border-bottom:1px solid #cedee2;text-align:right;overflow-wrap:anywhere}td:first-child,th:first-child{text-align:left}th{background:#eaf4f4}img{width:100%}tr,article,img{break-inside:avoid}article{padding:12px 0;border-bottom:1px solid #cedee2;overflow-wrap:anywhere}@media print{body{margin:0;font-size:10pt}img{break-before:page}a{text-decoration:none}}</style><header><b>LIJI NEXT &nbsp; / &nbsp; MORPHOMETRY</b><h1>颗粒尺寸分析报告</h1>"#,
    );
    write!(
        html,
        "v{} · {} 组 · {} 个视野 · {} 个入选颗粒</header>",
        env!("CARGO_PKG_VERSION"),
        s.groups.len(),
        fields.len(),
        s.groups.iter().map(|g| g.count).sum::<usize>()
    )
    .unwrap();
    html.push_str("<h2>粒径分布 · µm</h2><table><tr><th>样品</th><th>视野</th><th>颗粒</th><th>均值</th><th>D10</th><th>D50</th><th>D90</th></tr>");
    for g in &s.groups {
        write!(
            html,
            "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td>",
            escape(&g.name),
            g.fields,
            g.count,
            number(g.mean)
        )
        .unwrap();
        for i in 0..3 {
            write!(html, "<td>{}</td>", number(g.quantiles.map(|q| q[i]))).unwrap();
        }
        html.push_str("</tr>");
    }
    html.push_str("</table><p>等效圆直径 d = 2√(A/π)，A 为颗粒面积。组内按颗粒汇总，分位数采用线性插值。视野数不代表独立样品数，结果仅作描述性统计。空组无统计量。请核对标定、阈值与手动修正后使用。</p><h2>视野与分析条件</h2>");
    for (i, v) in fields.iter().enumerate() {
        let p = &v["settings"];
        let yes = |x: &Value| if x == true { "是" } else { "否" };
        write!(html,r#"<article><b>{} · {} / P{} </b> &nbsp; <a href="field-{:03}.csv">{} 个颗粒</a><br>{} bit · {} µm/px · 旧版标定 {} · 裁切范围 {} · 阈值 {} · 偏移 {}<br>范围 {}–{} µm · 暗颗粒 {} · 分水岭 {} · 去边界 {} · 标注屏蔽 {} · 修正 {} 次</article>"#,escape(v["group"].as_str().unwrap_or("")),escape(v["file"].as_str().unwrap_or("")),v["panel"],i+1,v["count"],v["bits"],v["um_per_px"],yes(&v["legacy"]),v["bounds"],v["threshold"],p["offset"],p["min_um"],p["max_um"],yes(&p["dark"]),yes(&p["split"]),yes(&p["drop_border"]),yes(&v["mask_annotations"]),v["edits"].as_array().map_or(0,Vec::len)).unwrap();
    }
    for n in 1..=s.groups.len().div_ceil(6) {
        write!(html, r#"<img src="comparison-{n}.svg" alt="分组对比 {n}">"#).unwrap();
    }
    html.push_str("<p><a href=\"fields.json\">完整分析参数</a> · <a href=\"summary.csv\">汇总数据</a></p></html>");
    std::fs::write(dir.join("report.html"), html)
}
#[test]
fn safe_names() {
    assert_eq!(escape("<img>&"), "&lt;img&gt;&amp;");
    assert_eq!(number(None), "—");
}
