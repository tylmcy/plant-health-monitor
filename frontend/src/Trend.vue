<script setup lang="ts">
import { computed, ref, watchEffect, onMounted, onBeforeUnmount } from "vue";
import * as echarts from "echarts/core";
import { LineChart } from "echarts/charts";
import {
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  LineChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  CanvasRenderer,
]);

type Metric = "score" | "reference" | "yellow" | "brown" | "cover";
interface Shot {
  id: number;
  taken: string;
  base: boolean;
  reason: string;
  score: number | null;
  reference?: { score: number } | null;
  metrics: Partial<Record<Exclude<Metric, "score" | "reference">, number>>;
}
interface Action {
  created: string;
  note: string;
  shot_id: number | null;
}
const props = defineProps<{
  shots: Shot[]; actions: Action[];
  routineCare: { created: string; routine: string; note: string }[];
}>();
const emit = defineEmits<{ pick: [id: number] }>();
const labels = {
  score: "当前评分",
  reference: "平滑参考（辅助）",
  yellow: "黄化比例",
  brown: "褐变比例",
  cover: "冠层覆盖",
};
const metric = ref<Metric>("score");
const fromDay = ref("");
const toDay = ref("");
const el = ref<HTMLElement>();
let chart: echarts.ECharts | undefined;
let observer: ResizeObserver | undefined;

// 日期表单按浏览器显示的日历日筛选，结束日包含全天。
function day(instant: string) {
  const date = new Date(instant);
  return new Date(+date - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
}
const invalid = computed(
  () => !!fromDay.value && !!toDay.value && fromDay.value > toDay.value,
);
function inRange(instant: string) {
  const value = day(instant);
  return (
    !invalid.value &&
    (!fromDay.value || value >= fromDay.value) &&
    (!toDay.value || value <= toDay.value)
  );
}
const events = computed(() =>
  [
    ...props.shots
      .filter((s) => s.base || s.reason)
      .map((s) => ({
        at: s.taken,
        title: s.base ? "健康基线" : "待重拍",
        note: s.reason,
        shot: s.id,
      })),
    ...props.routineCare.map((log) => ({
      at: log.created,
      title: log.routine,
      note: log.note,
      shot: null,
    })),
    ...props.actions.map((a) => ({
      at: a.created,
      title: "养护处置",
      note: a.note,
      shot: a.shot_id,
    })),
  ]
    .filter((event) => inRange(event.at))
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at)),
);

const groups = computed(() => {
  let segment = 0;
  const result = new Map<
    number,
    { value: [number, number | null]; shot: number }[]
  >();
  for (const shot of props.shots) {
    if (shot.base) segment++;
    if (shot.base || !inRange(shot.taken)) continue;
    const value = shot.reason
      ? null
      : metric.value === "score"
        ? shot.score
        : metric.value === "reference"
          ? (shot.reference?.score ?? null)
          : (shot.metrics[metric.value] ?? null);
    if (!result.has(segment)) result.set(segment, []);
    result
      .get(segment)!
      .push({ value: [Date.parse(shot.taken), value], shot: shot.id });
  }
  return [...result.values()];
});
const hasValues = computed(() =>
  groups.value.some((g) => g.some((p) => p.value[1] !== null)),
);
function draw() {
  const marks = events.value.map((event) => ({
    name: event.title,
    xAxis: Date.parse(event.at),
    label: { show: false },
    lineStyle: { color: event.title === "养护处置" ? "#92763e" : "#82938a" },
  }));
  const points = [
    ...groups.value.flat().map((p) => p.value[0]),
    ...marks.map((mark) => mark.xAxis),
  ];
  const unit = ["score", "reference"].includes(metric.value) ? " 分" : "%";
  chart?.setOption(
    {
      grid: { left: 46, right: 24, top: 22, bottom: 34 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (value: unknown) =>
          value == null ? "—" : value + unit,
      },
      xAxis: {
        type: "time",
        min: points.length ? Math.min(...points) : undefined,
        max: points.length ? Math.max(...points) : undefined,
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        axisLabel: { formatter: "{value}" + unit },
      },
      series: (groups.value.length ? groups.value : [[]]).map((data, i) => ({
        type: "line",
        name: labels[metric.value],
        data,
        symbolSize: 8,
        connectNulls: false,
        itemStyle: { color: "#2d7859" },
        markLine: i
          ? undefined
          : {
              silent: true,
              symbol: "none",
              data: [
                ...marks,
                ...(metric.value === "score" && hasValues.value
                  ? [
                      { yAxis: 80, name: "关注" },
                      { yAxis: 60, name: "严重" },
                    ]
                  : []),
              ],
            },
      })),
    },
    true,
  );
}
onMounted(() => {
  chart = echarts.init(el.value!);
  chart.on("click", (e: { data?: unknown }) => {
    const point = e.data as { shot?: number } | undefined;
    if (point?.shot) emit("pick", point.shot);
  });
  watchEffect(draw);
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(el.value!);
});
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div class="trend-controls">
    <label
      >指标<select v-model="metric">
        <option v-for="(label, key) in labels" :key="key" :value="key">
          {{ label }}
        </option>
      </select></label
    >
    <label>开始日期<input v-model="fromDay" type="date" /></label>
    <label>结束日期<input v-model="toDay" type="date" /></label>
    <button
      type="button"
      @click="
        fromDay = '';
        toDay = '';
      "
    >
      清除日期筛选
    </button>
  </div>
  <p v-if="metric === 'reference'" role="note">
    平滑参考仅用于观察趋势，不参与预警、报告或等级判定；当前评分请选择“当前评分”。
  </p>
  <p v-if="invalid" role="status">结束日期应在开始日期当天或之后。</p>
  <p v-else-if="!hasValues" role="status">所选日期内暂无此指标的有效观测。</p>
  <div
    ref="el"
    v-show="!invalid && (hasValues || events.length)"
    role="img"
    :aria-label="labels[metric] + '时间曲线'"
    class="chart"
  ></div>
  <ul v-if="events.length" class="timeline-events" aria-label="时间轴事件">
    <li v-for="(event, index) in events" :key="index">
      <button
        v-if="event.shot !== null"
        type="button"
        @click="emit('pick', event.shot)"
      >
        {{ event.title }} · {{ day(event.at) }}
      </button>
      <strong v-else>{{ event.title }} · {{ day(event.at) }}</strong>
      <span v-if="event.note">{{ event.note }}</span>
    </li>
  </ul>
</template>

<style scoped>
.trend-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 10px;
}
.trend-controls label {
  min-width: 0;
}
.trend-controls select {
  padding: 9px;
  font: inherit;
}
.timeline-events {
  padding-left: 20px;
}
.timeline-events li {
  padding: 4px 0;
  overflow-wrap: anywhere;
}
.timeline-events span {
  margin-left: 8px;
}
</style>
