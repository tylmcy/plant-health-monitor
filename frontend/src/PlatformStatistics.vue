<script setup lang="ts">
import { nextTick, onMounted, ref } from "vue";

type Detail = "" | "plants" | "events";
type Row = {
  id: number;
  name?: string;
  owner__username?: string;
  plant__name?: string;
  plant_id?: number;
  start__taken?: string;
  start__level?: string;
  ended?: boolean;
};
type Statistics = {
  start: string;
  end: string;
  users: number;
  plants: number;
  events: number;
  levels: Record<string, number>;
  can_view_events: boolean;
  rows?: Row[];
  page?: number;
  pages?: number;
};
defineEmits<{home:[]}>();
const props = defineProps<{ api: (path: string) => Promise<Statistics> }>();
const data = ref<Statistics>();
const start = ref(""),
  end = ref(""),
  detail = ref<Detail>(""),
  level = ref("");
const busy = ref(false),
  error = ref("");
const detailHeading = ref<HTMLElement>();
const levels = ["严重", "关注", "正常", "待评估"];
const date = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

// 明细翻页使用已应用的日期；表单中的修改在点击查询后生效。
async function load(kind: Detail = "", group = "", page = 1, apply = false) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  const params = new URLSearchParams();
  if (data.value) {
    params.set("start", apply ? start.value : data.value.start);
    params.set("end", apply ? end.value : data.value.end);
  }
  if (kind) {
    params.set("detail", kind);
    params.set("page", String(page));
    if (kind === "plants") params.set("level", group);
  }
  try {
    const result = await props.api("stats?" + params);
    data.value = result;
    if (apply || !start.value) {
      start.value = result.start;
      end.value = result.end;
    }
    detail.value = kind;
    level.value = group;
    if (kind) {
      await nextTick();
      detailHeading.value?.focus();
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
// 收起明细后回到概览标题，键盘和触屏用户都能继续选择其他等级。
const heading = ref<HTMLElement>();
function closeDetail() {
  detail.value = "";
  heading.value?.focus();
  heading.value?.scrollIntoView({block:"start"});
}
onMounted(() => load());
</script>

<template>
  <section>
    <button @click="$emit('home')">← 返回管理工作台</button>
    <h1 ref="heading" tabindex="-1">平台统计</h1>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="busy" role="status">正在读取统计…</p>
    <button v-if="!data && error" @click="load()">重试</button>
    <template v-if="data">
      <article>
        <h2>当前植物分布</h2>
        <p>{{ data.users }} 位用户 · {{ data.plants }} 株植物</p>
        <table>
          <thead>
            <tr>
              <th>当前等级</th>
              <th>植物数</th>
              <th>占比</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in levels" :key="item">
              <th>{{ item }}</th>
              <td>
                <button
                  :disabled="busy"
                  :aria-label="item + '植物明细'"
                  @click="load('plants', item)"
                >
                  {{ data.levels[item] || 0 }} 株
                </button>
              </td>
              <td>
                {{
                  data.plants
                    ? Math.round(((data.levels[item] || 0) / data.plants) * 100)
                    : 0
                }}%
              </td>
            </tr>
          </tbody>
        </table>
      </article>
      <article>
        <h2>期间新发预警</h2>
        <form @submit.prevent="load('', '', 1, true)">
          <label>开始日期<input type="date" required v-model="start" /></label>
          <label
            >结束日期<input type="date" required :min="start" v-model="end"
          /></label>
          <button :disabled="busy">查询期间</button>
        </form>
        <p>
          {{ data.start }} 至
          {{ data.end }}，按首次触发的拍摄日期统计（北京时间）。
        </p>
        <button
          v-if="data.can_view_events"
          :disabled="busy"
          @click="load('events')"
        >
          查看 {{ data.events }} 次新发预警
        </button>
        <span v-else>{{ data.events }} 次新发预警</span>
      </article>
      <article v-if="detail" aria-live="polite">
        <button @click="closeDetail()">← 返回统计概览</button>
        <h2 tabindex="-1" ref="detailHeading">
          {{ detail === "plants" ? level + "植物明细" : "新发预警明细" }}
        </h2>
        <p v-if="!data.rows?.length">没有符合条件的记录。</p>
        <ul v-else>
          <li v-for="row in data.rows" :key="row.id">
            <template v-if="detail === 'plants'"
              >{{ row.name }} · 档案 #{{ row.id }} ·
              {{ row.owner__username }}</template
            >
            <template v-else
              >{{ row.plant__name }} · 档案 #{{ row.plant_id }} · 事件 #{{
                row.id
              }}<br />{{ date.format(new Date(row.start__taken!)) }} 触发{{
                row.start__level
              }}
              · {{ row.ended ? "已结束" : "跟进中" }}</template
            >
          </li>
        </ul>
        <div v-if="(data.pages || 0) > 1">
          <button
            :disabled="busy || data.page === 1"
            @click="load(detail, level, data.page! - 1)"
          >
            上一页
          </button>
          第 {{ data.page }} / {{ data.pages }} 页
          <button
            :disabled="busy || data.page === data.pages"
            @click="load(detail, level, data.page! + 1)"
          >
            下一页
          </button>
        </div>
      </article>
    </template>
  </section>
</template>
