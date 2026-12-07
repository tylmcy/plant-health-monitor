<script setup lang="ts">
import { computed, ref, watch } from "vue";

type Kind = "拍摄" | "预警" | "处置" | "日常养护";
type Shot = {
  id: number;
  taken: string;
  base: boolean;
  reason: string;
  score: number | null;
  analysis?: { score: number } | null;
  level: string;
};
type History = {
  shots: Shot[];
  routine_care: { id: number; routine: string; note: string; created: string }[];
  alerts: { id: number; start_id: number; ended: boolean }[];
  actions: {
    id: number;
    created: string;
    note: string;
    shot_id: number | null;
  }[];
};
type Entry = {
  key: string;
  kind: Kind;
  date: string;
  title: string;
  shot: number | null;
};
const props = defineProps<{
  plants: { id: number; name: string }[];
  api: (path: string) => Promise<History>;
}>();
const emit = defineEmits<{ report: [plant: number, shot: number]; care: [plant: number] }>();
const selected = ref<number>();
const filter = ref<Kind | "全部">("全部");
const history = ref<History>();
const loading = ref(false),
  error = ref(""),
  retry = ref(0),
  page = ref(1);
const pageSize = 10;
const format = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Asia/Shanghai",
});

// 档案可能在另一个入口增删，保留仍有效的选择。
watch(
  () => props.plants,
  (plants) => {
    if (!plants.some((p) => p.id === selected.value))
      selected.value = plants[0]?.id;
  },
  { immediate: true },
);

// 忽略之前选中植物的迟到响应，避免在新植物名下显示旧记录。
watch(
  [selected, retry],
  async ([id], _, cleanup) => {
    let active = true;
    cleanup(() => {
      active = false;
    });
    history.value = undefined;
    error.value = "";
    page.value = 1;
    loading.value = id !== undefined;
    if (id === undefined) return;
    try {
      const result = await props.api("plants/" + id);
      if (active) history.value = result;
    } catch (e) {
      if (active) error.value = (e as Error).message;
    } finally {
      if (active) loading.value = false;
    }
  },
  { immediate: true },
);
watch(filter, () => {
  page.value = 1;
});

// 预警以首次触发观测定位，处置始终按实际记录时间排序。
const entries = computed(() => {
  const data = history.value;
  if (!data) return [];
  const shots = new Map(data.shots.map((s) => [s.id, s]));
  const rows: Entry[] = data.shots.map((s) => ({
    key: "shot-" + s.id,
    kind: "拍摄",
    date: s.taken,
    shot: s.id,
    title: s.base
      ? "健康基线"
      : s.reason
        ? "待重拍 · " + s.reason
        : (s.analysis?.score ?? s.score) + " 分 · " + s.level,
  }));
  for (const event of data.alerts) {
    const shot = shots.get(event.start_id);
    if (shot)
      rows.push({
        key: "event-" + event.id,
        kind: "预警",
        date: shot.taken,
        shot: shot.id,
        title: shot.level + "预警 · " + (event.ended ? "已结束" : "跟进中"),
      });
  }
  for (const action of data.actions)
    rows.push({
      key: "action-" + action.id,
      kind: "处置",
      date: action.created,
      shot: action.shot_id,
      title: action.note,
    });
  for (const log of data.routine_care)
    rows.push({
      key: "routine-" + log.id, kind: "日常养护", date: log.created,
      shot: null, title: log.note ? log.routine + " · " + log.note : log.routine,
    });
  return rows
    .filter((r) => filter.value === "全部" || r.kind === filter.value)
    .sort((a, b) => Date.parse(b.date) - Date.parse(a.date));
});
const pages = computed(() => Math.ceil(entries.value.length / pageSize));
const visible = computed(() =>
  entries.value.slice((page.value - 1) * pageSize, page.value * pageSize),
);
</script>
<template>
  <article aria-label="养护历史">
    <h2>养护历史</h2>
    <p v-if="!plants.length">
      建立第一株绿植档案后，可在这里回看拍摄、预警和处置记录。
    </p>
    <template v-else>
      <div class="row">
        <label
          >选择植物<select v-model="selected">
            <option v-for="p in plants" :key="p.id" :value="p.id">
              {{ p.name }} · #{{ p.id }}
            </option>
          </select></label
        >
        <label
          >记录类型<select v-model="filter">
            <option
              v-for="type in ['全部', '拍摄', '预警', '处置', '日常养护']"
              :key="type"
            >
              {{ type }}
            </option>
          </select></label
        >
      </div>
      <button v-if="selected !== undefined" type="button" @click="emit('care', selected)">管理该株养护</button>
      <p v-if="loading" role="status">正在读取记录…</p>
      <p v-else-if="error" role="alert">
        {{ error }} <button @click="retry++">重试</button>
      </p>
      <p v-else-if="!entries.length">这株植物暂无此类记录。</p>
      <template v-else>
        <ul class="records">
          <li v-for="entry in visible" :key="entry.key">
            <small
              >{{ entry.kind }} ·
              {{ format.format(new Date(entry.date)) }}</small
            >
            <div>{{ entry.title }}</div>
            <button
              v-if="entry.shot !== null"
              @click="emit('report', selected!, entry.shot)"
            >
              查看关联报告
            </button>
            <small v-else-if="entry.kind === '处置'">关联影像已移除</small>
          </li>
        </ul>
        <div v-if="pages > 1" class="row">
          <button :disabled="page === 1" @click="page--">上一页</button>第
          {{ page }} / {{ pages }} 页<button
            :disabled="page === pages"
            @click="page++"
          >
            下一页
          </button>
        </div>
      </template>
    </template>
  </article>
</template>
<style scoped>
.records {
  list-style: none;
  padding: 0;
}
.records li {
  padding: 0.7rem 0;
  border-bottom: 1px solid #d9e0d4;
  overflow-wrap: anywhere;
}
.records li div {
  margin: 0.25rem 0;
}
</style>
