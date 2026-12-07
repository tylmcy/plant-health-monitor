<script setup lang="ts">
import { onMounted, ref } from "vue";
type Totals = {users:number; plants:number; recent:number; levels:Record<string,number>};
const props = defineProps<{statistics:boolean; sections:string[]; api:(path:string)=>Promise<Totals>}>();
const emit = defineEmits<{navigate:[section:string]}>();
const summary = ref<Totals>(), error = ref("");
const levels = ["正常","关注","严重","待评估"];
const tasks:Record<string,string> = {权限管理:"维护账号资料、角色组和访问权限",数据管理:"查阅跨账号档案、核对原图和审核记录",统计:"按日期分析预警并追溯对应档案"};
// 首页与统计明细读取同一接口，确保数量和等级口径一致。
async function refresh() {
  error.value = "";
  try { summary.value = await props.api("stats"); }
  catch (e) { error.value = (e as Error).message; }
}
onMounted(() => { if (props.statistics) refresh(); });
</script>
<template>
<section class="admin-overview">
  <h1>管理工作台</h1>
  <template v-if="statistics">
    <p v-if="error" role="alert">{{ error }} <button @click="refresh()">重试</button></p>
    <p v-else-if="!summary" role="status">正在读取全平台概览…</p>
    <template v-if="summary"><div class="summary">
      <div><span>平台用户总数</span><strong>{{ summary.users }} <small>人</small></strong></div>
      <div><span>监测植物总数</span><strong>{{ summary.plants }} <small>株</small></strong></div>
      <div><span>近 30 天新发预警</span><strong>{{ summary.recent }} <small>次</small></strong></div>
    </div>
    <article><h2>当前预警等级分布</h2><div class="distribution" v-for="(item,index) in levels" :key="item">
      <span>{{ item }}</span><div class="track"><i :class="'level-'+index" :style="{width:(summary.plants ? 100*(summary.levels[item]||0)/summary.plants : 0)+'%'}"/></div>
      <span>{{ summary.levels[item]||0 }} 株 · {{ summary.plants ? (100*(summary.levels[item]||0)/summary.plants).toFixed(1) : '0' }}%</span>
    </div></article></template>
  </template>
  <div class="admin-sections"><article v-for="s in sections" :key="s"><h2>{{ s==='统计' ? '数据统计' : s }}</h2>
    <p>{{ tasks[s] }}</p><button @click="emit('navigate',s)">进入{{ s==='统计' ? '数据统计' : s }}</button></article></div>
  <p v-if="!sections.length">此管理员账号尚未取得管理权限，请联系超级管理员分配角色。</p>
</section>
</template>
<style scoped>
.admin-sections{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:1rem}
.distribution{display:grid;grid-template-columns:4em 1fr 8.5em;align-items:center;gap:1rem;margin:.8rem 0}
.distribution span:last-child{text-align:right}.track{height:.65rem;background:#edf0e8;border-radius:1rem;overflow:hidden}
.track i{height:100%;display:block;background:#568668}.track .level-1{background:#bd8a36}.track .level-2{background:#b95f47}.track .level-3{background:#9ca89e}
</style>
