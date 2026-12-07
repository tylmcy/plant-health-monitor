<script setup lang="ts">
import { ref, watch } from "vue";

type Routine = { id: number; routine: string; note: string; created: string };
const props = defineProps<{
  logs: Routine[];
  busy: boolean;
  interval: number;
  pausedUntil: string | null;
  today: string;
  currentTime: string;
}>();
const emit = defineEmits<{
  save: [operation: "log" | "reminder", data: FormData];
  interval: [];
}>();
const until = ref("");
// 表单随档案返回的当前设置同步，已过期的日期自然恢复。
watch(() => props.pausedUntil, value => {
  until.value = value && value >= props.today ? value : "";
}, { immediate: true });

function submit(operation: "log" | "reminder", event: Event) {
  emit("save", operation, new FormData(event.currentTarget as HTMLFormElement));
}
function resume() {
  emit("save", "reminder", new FormData());
}
const format = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Shanghai",
});
</script>

<template>
  <article id="plant-care" aria-label="日常养护">
    <h2>日常养护</h2>
    <form @submit.prevent="submit('log', $event)">
      <div class="row">
        <label>养护类型<select name="routine"><option v-for="type in ['浇水', '换盆', '移位', '施肥', '修剪', '其他']" :key="type">{{ type }}</option></select></label>
        <label>养护时间<input name="taken" type="datetime-local" :value="currentTime.slice(0, 16)" required /></label>
      </div>
      <label>备注（可选）<textarea name="note" maxlength="1200" rows="2" /></label>
      <div><button class="primary" :disabled="busy">记录养护</button></div>
    </form>
    <h3>最近养护</h3>
    <p v-if="!logs.length">暂无日常养护记录。</p>
    <ul v-else>
      <li v-for="log in logs.slice(0, 5)" :key="log.id">
        <strong>{{ log.routine }}</strong> · {{ format.format(new Date(log.created)) }}
        <p v-if="log.note">{{ log.note }}</p>
      </li>
    </ul>
    <p v-if="logs.length > 5">完整记录可在个人中心的「养护历史」查看。</p>

    <h3>拍摄提醒偏好</h3>
    <div class="row">
      <p>每 {{ interval }} 天拍摄一次。{{ pausedUntil && pausedUntil >= today ? '提醒暂缓至 ' + pausedUntil + '（含当天）。' : '拍摄提醒已启用。' }}</p>
      <button type="button" @click="emit('interval')">修改拍摄间隔</button>
    </div>
    <form class="row" @submit.prevent="submit('reminder', $event)">
      <label>暂缓至<input v-model="until" name="until" type="date" :min="today" required /></label>
      <button :disabled="busy">暂缓拍摄提醒</button>
      <button v-if="pausedUntil && pausedUntil >= today" type="button" :disabled="busy" @click="resume">恢复拍摄提醒</button>
    </form>
    <p><small>暂缓仅作用于常规拍摄。预警和待复测仍会显示。</small></p>
  </article>
</template>

<style scoped>
.row { align-items: end; }
li { overflow-wrap: anywhere; }
li p { margin: 3px 0; white-space: pre-wrap; }
</style>
