<script setup lang="ts">
import { computed, ref, watch } from "vue";

const indicators = { yellow: "黄化比例", brown: "褐变比例", cover: "冠层覆盖率" } as const;
type Metric = keyof typeof indicators;
const metricKeys = Object.keys(indicators) as Metric[];
interface Observation {
  id: number;
  taken: string;
  base: boolean;
  reason: string;
  ref: number | null;
  score: number | null;
  analysis?: { score: number } | null;
  metrics: Partial<Record<Metric, number>>;
  level: string;
  version: string;
}
const props = defineProps<{ shots: Observation[] }>();
const emit = defineEmits<{ pick: [id: number] }>();
const earlier = ref(0);
const later = ref(0);
// 每次重新打开档案，选择最近两次，保留同日不同时间的记录。
watch(() => props.shots, (shots) => {
  later.value = Math.max(0, shots.length - 1);
  earlier.value = Math.max(0, later.value - 1);
}, {immediate: true});
const pair = computed(() => [props.shots[earlier.value], props.shots[later.value]]);
// 用原始指标的百分点差解释视觉变化，独立于预警规则。
const changes = computed(() => {
  const [a, b] = pair.value;
  if (!a || !b || a.reason || b.reason) return [];
  return metricKeys.flatMap(key => {
    const before = a.metrics[key], after = b.metrics[key];
    return before == null || after == null ? [] : [{
      label: indicators[key], before, after,
      delta: new Intl.NumberFormat("zh-CN", { signDisplay: "exceptZero", maximumFractionDigits: 3 }).format(after - before),
    }];
  });
});
const summary = computed(() => {
  const [a,b] = pair.value;
  if (a.reason || b.reason) return "含待重拍记录，无法计算分差。";
  if (a.score === null || b.score === null) return "基线照片仅作参照。";
  if (a.ref !== b.ref || a.version !== b.version) return "基线或算法版本不同，两次评分需分别解读。";
  const diff = +((b.analysis?.score ?? b.score) - (a.analysis?.score ?? a.score)).toFixed(2);
  return diff === 0 ? "两次评分相同。" : `较晚一次${diff > 0 ? '上升' : '下降'} ${Math.abs(diff)} 分。`;
});
function dateLabel(s: Observation) {
  return new Date(s.taken).toLocaleString("zh-CN", {hour12:false});
}
// 先选择任意较晚观测时，自动把左栏移到可用的前一条。
function changeLater() {
  earlier.value = Math.min(earlier.value, later.value - 1);
}
</script>
<template>
  <article aria-label="双日影像对照">
    <h2>双日影像对照</h2>
    <p v-if="shots.length < 2">再上传一次观测，即可与这次拍摄并列对照。</p>
    <template v-else>
      <div class="comparison">
        <figure v-for="(shot, side) in pair" :key="side">
          <label v-if="side === 0">较早拍摄
            <select v-model.number="earlier"><option v-for="(s,i) in shots.slice(0,later)" :key="s.id" :value="i">{{dateLabel(s)}}</option></select>
          </label>
          <label v-else>较晚拍摄
            <select v-model.number="later" @change="changeLater"><option v-for="(s,i) in shots.slice(1)" :key="s.id" :value="i+1">{{dateLabel(s)}}</option></select>
          </label>
          <a :href="'/api/images/'+shot.id+'/original'" target="_blank"><img :src="'/api/images/'+shot.id+'/original'" :alt="dateLabel(shot)+' 原图'"></a>
          <figcaption>{{ shot.base ? '健康基线' : shot.reason ? '待重拍' : (shot.analysis?.score ?? shot.score)+' 分' }}</figcaption>
          <button @click="emit('pick', shot.id)">{{side === 0 ? '较早' : '较晚'}}记录详情</button>
        </figure>
      </div>
      <p role="status">{{summary}}</p>
      <table v-if="changes.length" aria-label="两日视觉指标变化">
        <thead><tr><th>指标</th><th>较早</th><th>较晚</th><th>变化（百分点）</th></tr></thead>
        <tbody><tr v-for="item in changes" :key="item.label"><th scope="row">{{ item.label }}</th><td>{{ item.before }}%</td><td>{{ item.after }}%</td><td>{{ item.delta }}</td></tr></tbody>
      </table>
    </template>
  </article>
</template>
<style scoped>
.comparison {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(8px,2vw,22px)}
.comparison label {font-size:14px}
.comparison select {width:100%;min-width:0;padding:7px 2px;font:inherit}
.comparison img {display:block;margin-top:10px;width:100%;height:clamp(110px,22vw,240px);object-fit:contain;background:#e7ece4}
.comparison button {font-size:14px}
</style>
