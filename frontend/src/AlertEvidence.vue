<script setup lang="ts">
import { computed } from "vue";

interface Observation {
  id: number;
  taken: string;
  score: number | null;
  score_level: string | null;
  level: string;
  trend: string;
}
interface Action {
  id: number;
  created: string;
  note: string;
  shot_id: number | null;
}
interface Alert {
  id: number;
  start_id: number;
  last_id: number;
  ended: boolean;
  has_action: boolean;
}
const props = defineProps<{
  alert: Alert;
  shots: Observation[];
  actions: Action[];
  busy: boolean;
}>();
const emit = defineEmits<{
  pick: [id: number];
  capture: [];
  save: [event: Event];
}>();
const rank: Record<string, number> = { 正常: 0, 关注: 1, 严重: 2 };
const format = (value: string) =>
  new Date(value).toLocaleString("zh-CN", { hour12: false });
const observations = computed(() => {
  const first = props.shots.findIndex(
    (shot) => shot.id === props.alert.start_id,
  );
  const last = props.shots.findIndex((shot) => shot.id === props.alert.last_id);
  return first >= 0 && last >= first
    ? props.shots.slice(first, last + 1).filter((shot) => shot.score !== null)
    : [];
});
const evidence = computed(() => {
  const ids = new Set(observations.value.map((shot) => shot.id));
  const actions = props.actions.filter(
    (action) => action.shot_id !== null && ids.has(action.shot_id),
  );
  const history = observations.value.map((shot, index) => {
    const previous = observations.value[index - 1];
    return {
      at: shot.taken,
      key: "shot-" + shot.id,
      shot,
      title: !previous
        ? "首次触发"
        : rank[shot.level] > rank[previous.level]
          ? "预警升级"
          : "后续观测",
    };
  });
  // 用实际处置时间排序，仍可从处置跳回它所依据的观测。
  return [
    ...history,
    ...actions.map((action) => ({
      at: action.created,
      key: "action-" + action.id,
      action,
    })),
  ].sort((left, right) => Date.parse(left.at) - Date.parse(right.at));
});
const awaitingCapture = computed(
  () =>
    !props.alert.ended &&
    props.actions.some((action) => action.shot_id === props.alert.last_id),
);
const scoreChange = computed(() => {
  const first = observations.value[0]?.score;
  const last = observations.value.at(-1)?.score;
  if (first == null || last == null || observations.value.length < 2)
    return null;
  return +(last - first).toFixed(2);
});
</script>

<template>
  <details class="alert-evidence" :open="!alert.ended">
    <summary>
      <strong>{{
        alert.ended ? "已结束" : alert.has_action ? "待复测" : "监测中"
      }}</strong>
      <span v-if="observations[0]"
        >触发于 {{ format(observations[0].taken) }}</span
      >
    </summary>
    <p v-if="scoreChange !== null">
      相对首次触发，评分{{
        scoreChange === 0
          ? "持平"
          : (scoreChange > 0 ? "上升 " : "下降 ") +
            Math.abs(scoreChange) +
            " 分"
      }}。
    </p>
    <ol aria-label="预警事件时间线">
      <li v-for="row in evidence" :key="row.key">
        <div v-if="'shot' in row">
          <strong>{{ row.title }}</strong>
          <span
            >{{ format(row.shot.taken) }} · {{ row.shot.score }} 分 ·
            {{ row.shot.level }}</span
          >
          <p v-if="row.shot.score_level !== row.shot.level">
            持续下降触发时序预警。
          </p>
          <p v-else-if="row.shot.level !== '正常'">
            单次评分达到{{ row.shot.level }}阈值。{{ row.shot.trend }}
          </p>
          <button type="button" @click="emit('pick', row.shot.id)">
            查看{{ row.title }}报告
          </button>
        </div>
        <div v-else class="alert-action">
          <strong>养护处置</strong><span>{{ format(row.action.created) }}</span>
          <p>{{ row.action.note }}</p>
          <button
            v-if="row.action.shot_id !== null"
            type="button"
            @click="emit('pick', row.action.shot_id)"
          >
            查看处置依据
          </button>
        </div>
      </li>
    </ol>
    <p v-if="awaitingCapture">已记录处置，等待新的有效观测。</p>
    <button
      v-if="!alert.ended && alert.has_action"
      type="button"
      @click="emit('capture')"
    >
      上传复测照片
    </button>
    <form v-if="!alert.ended" @submit.prevent="emit('save', $event)">
      <input type="hidden" name="alert" :value="alert.id" />
      <label
        >处置记录<input
          name="note"
          required
          maxlength="1200"
          placeholder="记录观察到的现象和采取的措施"
      /></label>
      <button :disabled="busy">保存处置</button>
    </form>
  </details>
</template>

<style scoped>
.alert-evidence {
  padding: 12px 0;
  border-top: 1px solid #d5dfd2;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
}
summary span,
li span {
  margin-inline-start: 8px;
  color: #52675a;
}
ol {
  padding-inline-start: 20px;
}
li {
  margin-block: 12px;
}
li p {
  margin-block: 6px;
}
.alert-action {
  margin-top: 8px;
  padding: 8px 12px;
  border-inline-start: 2px solid #9caf92;
  background: #f0f4eb;
}
form {
  margin-top: 12px;
}
</style>
