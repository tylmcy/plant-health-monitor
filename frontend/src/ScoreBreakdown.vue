<script setup lang="ts">
// 各项实得分由后端规则上限减去观测保存的扣分，复用同一份明细展示。
type Metric = "yellow" | "brown" | "cover";
type Metrics = Record<Metric, number>;
defineProps<{
  shot: { score: number; metrics: Metrics; deductions: Metrics };
  preview?: boolean;
  baseline?: { metrics: Metrics };
  rules: Record<Metric, { cap: number; span: number; direction: number }>;
}>();
const indicators: { key: Metric; label: string; change: string }[] = [
  { key: "yellow", label: "黄化比例", change: "黄化增加时扣分" },
  { key: "brown", label: "褐变比例", change: "褐变增加时扣分" },
  { key: "cover", label: "冠层覆盖率", change: "冠层覆盖减少时扣分" },
];
const format = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
</script>

<template>
  <div class="scoring">
    <p>以同一株植物的健康基线为参照。各项实得分相加，得到总分 <strong>{{ format.format(shot.score) }} / 100</strong>。</p>
    <dl class="scores">
      <div v-for="{ key, label, change } in indicators" :key="key">
        <dt>{{ label }}</dt>
        <dd><strong>{{ format.format(rules[key].cap - shot.deductions[key]) }}</strong> / {{ rules[key].cap }} 分</dd>
        <dd v-if="baseline">基线 {{ baseline.metrics[key] }}% → 本次 {{ shot.metrics[key] }}%</dd>
        <dd v-else>本次 {{ shot.metrics[key] }}%</dd>
        <dd>{{ preview ? change : (shot.deductions[key] ? '扣 ' + format.format(shot.deductions[key]) + ' 分' : '未扣分') + ' · ' + change }}</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped>
.scoring > p { margin: 12px 0; }
.scores { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 0; }
.scores > div { border: 1px solid var(--line); background: #f8faf5; border-radius: 12px; padding: 12px; overflow-wrap: anywhere; }
dt { font-weight: 650; }
dd { margin: 5px 0 0; font-size: 13px; color: var(--muted); }
dd strong { font-size: 23px; color: var(--ink); }
@media (max-width: 540px) { .scores { grid-template-columns: 1fr; } }
</style>
