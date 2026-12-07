// 在 Node 中使用项目已有 ECharts 输出两株植物的实拍评分与时序升级位置。
const fs = require("node:fs");
const path = require("node:path");
const echarts = require(
  require.resolve("echarts", {
    paths: [path.join(__dirname, "../../../frontend")],
  }),
);
const result = JSON.parse(
  fs.readFileSync(path.join(__dirname, "结果.json"), "utf8"),
);
const chart = echarts.init(null, null, {
  renderer: "svg",
  ssr: true,
  width: 920,
  height: 540,
});
const dates = [
  ...new Set(
    Object.values(result.plants)
      .flat()
      .map((r) => r.day),
  ),
].sort();
const names = Object.keys(result.plants);
const titles = [
  { text: "两株绿植的实拍评分与时序预警", top: 8, left: 20 },
  {
    text: "橙色菱形表示仅由时序规则新增的关注提示；虚线为 80 分关注阈值。",
    top: 43,
    left: 20,
    textStyle: { fontSize: 14, fontWeight: "normal" },
  },
];
const grids = [],
  xs = [],
  ys = [],
  series = [];
for (const [i, name] of names.entries()) {
  const top = 112 + i * 210;
  titles.push({
    text: name,
    top: top - 28,
    left: 38,
    textStyle: { fontSize: 16 },
  });
  const rows = new Map(result.plants[name].map((r) => [r.day, r.primary]));
  grids.push({ left: 62, right: 32, top, height: 144 });
  xs.push({
    type: "category",
    gridIndex: i,
    data: dates.map((d) => d.slice(5)),
    boundaryGap: false,
    axisLabel: { interval: 6 },
  });
  ys.push({ type: "value", gridIndex: i, min: 0, max: 100, interval: 25 });
  series.push({
    type: "line",
    xAxisIndex: i,
    yAxisIndex: i,
    data: dates.map((d) => rows.get(d)?.score ?? null),
    connectNulls: false,
    symbolSize: 4,
    lineStyle: { color: "#176454" },
    itemStyle: { color: "#176454" },
    markLine: {
      symbol: "none",
      label: { show: false },
      lineStyle: { color: "#8b7763", type: "dashed" },
      data: [{ yAxis: 80 }],
    },
  });
  series.push({
    type: "scatter",
    symbol: "diamond",
    symbolSize: 12,
    xAxisIndex: i,
    yAxisIndex: i,
    itemStyle: { color: "#ab4a0b" },
    data: dates.flatMap((d, index) => {
      const row = rows.get(d);
      return row && row.absolute !== row.temporal ? [[index, row.score]] : [];
    }),
  });
}
chart.setOption({
  animation: false,
  backgroundColor: "white",
  textStyle: { fontFamily: "sans-serif" },
  title: titles,
  grid: grids,
  xAxis: xs,
  yAxis: ys,
  series,
});
fs.writeFileSync(
  path.join(__dirname, "实拍时序对照.svg"),
  chart.renderToSVGString(),
);
chart.dispose();
