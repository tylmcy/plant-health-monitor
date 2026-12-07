<script setup lang="ts">
import MemberAccess from "./MemberAccess.vue";
import { computed, onBeforeUnmount, ref, watch } from "vue";

type Catalog = "users" | "groups" | "plants" | "shots";
type Row = {id:number; title:string; fields:string[]; url:string; is_base?:boolean; editable_role?:boolean; delete_url?:string};
type Result = {rows:Row[]; total:number; pages:number; page:number};
const review = ref<Row>(), reason = ref(""), reviewing = ref(false), reviewError = ref("");
const preview = ref<Row>();
const member = ref<Row>(), notice = ref("");
defineEmits<{home:[]}>();
const props = defineProps<{section:string; catalogs:Catalog[]; manageRoles:boolean; reviewShots:boolean; api:(path:string,form?:FormData)=>Promise<any>}>();
const definitions = {
  users: {name:"用户账号", columns:["登录账号","显示名称","账号身份","角色组","状态"], hint:"搜索登录账号、显示名称或邮箱"},
  groups: {name:"角色与权限", columns:["角色组","成员数","权限数"], hint:"搜索角色组名称"},
  plants: {name:"监测档案", columns:["植物","品种","所属账号","下次拍摄"], hint:"搜索植物、品种或所属账号"},
  shots: {name:"监测影像", columns:["植物","拍摄时间","类型","质检结果"], hint:"搜索植物、所属账号或质检说明"},
};
const tabs = computed(() => props.catalogs.filter(k => props.section === "权限管理" ? ["users","groups"].includes(k) : ["plants","shots"].includes(k)));
const kind = ref<Catalog>("users"), query = ref(""), applied = ref(""), quality = ref("");
const plant = ref<Row>(), result = ref<Result>(), error = ref(""), busy = ref(false);
const parentList = ref("");
const currentPage = ref(1);
// 列表上下文写入本站 URL，返回与刷新都能恢复已应用的筛选和页码。
function listQuery() {
  const params = new URLSearchParams({workspace:kind.value});
  if (applied.value) params.set("q",applied.value);
  if (quality.value) params.set("quality",quality.value);
  if (currentPage.value > 1) params.set("page",String(currentPage.value));
  if (plant.value) {
    params.set("plant",String(plant.value.id));
    params.set("name",plant.value.title);
    if (parentList.value) params.set("parent",parentList.value);
  }
  return params.toString();
}
function formLink(path:string) {
  const url = new URL(path,location.origin);
  url.searchParams.set("origin_list",listQuery());
  return url.pathname+url.search;
}
function restore(params:URLSearchParams) {
  const catalog = params.get("workspace") as Catalog;
  kind.value = tabs.value.includes(catalog) ? catalog : tabs.value[0];
  preview.value = review.value = member.value = undefined;
  notice.value = "";
  query.value = applied.value = params.get("q") || "";
  quality.value = params.get("quality")==="flagged" ? "flagged" : "";
  const id = Number(params.get("plant"));
  plant.value = kind.value==="shots" && id>0 ? {id,title:params.get("name") || "档案 #"+id,fields:[],url:""} : undefined;
  parentList.value = params.get("parent") || "";
  load(Math.max(1,Number(params.get("page")) || 1));
}
function returnToPlants() {
  restore(new URLSearchParams(parentList.value || "workspace=plants"));
}
let revision = 0;
// 离开目录后，旧查询不能覆盖新页面的地址。
onBeforeUnmount(() => { revision++; });
// 快速切换目录时仅展示最后一次查询，避免把上一目录的数据放进新表头。
async function load(page = 1) {
  currentPage.value = page;
  history.replaceState(null,"","/?"+listQuery());
  const ticket = ++revision;
  busy.value = true;
  result.value = undefined;
  error.value = "";
  const params = new URLSearchParams({q:applied.value,page:String(page),quality:quality.value});
  if (plant.value) params.set("plant",String(plant.value.id));
  try {
    const data = await props.api("management/" + kind.value + "?" + params);
    if (ticket === revision) {
      result.value = data;
      currentPage.value = data.page;
      history.replaceState(null,"","/?"+listQuery());
    }
  } catch (e) {
    if (ticket === revision) error.value = (e as Error).message;
  } finally {
    if (ticket === revision) busy.value = false;
  }
}
function select(next:Catalog, scope?:Row) {
  preview.value = review.value = undefined;
  member.value = undefined;
  notice.value = "";
  parentList.value = scope ? listQuery() : "";
  kind.value = next;
  plant.value = scope;
  query.value = applied.value = quality.value = "";
  load();
}
// 审核员先核对明确选中的原图，再提交撤除原因。
async function confirmReview() {
  if (!review.value || reviewing.value) return;
  reviewing.value = true;
  reviewError.value = "";
  try {
    const f = new FormData();
    f.set("reason", reason.value);
    await props.api("management/shots/" + review.value.id + "/review", f);
    review.value = undefined;
    notice.value = "影像已撤除，档案预警和审核记录已更新。";
    await load(result.value?.page);
  } catch(e) { reviewError.value = (e as Error).message; }
  finally {reviewing.value = false;}
}
watch(() => props.section, () => { if (tabs.value.length) restore(new URLSearchParams(location.search)); }, {immediate:true});
</script>
<template>
<section class="admin-directory">
  <button @click="$emit('home')">← 返回管理工作台</button>
  <h1>{{ section }}</h1>
  <div class="row"><button v-for="tab in tabs" :key="tab" :aria-pressed="kind===tab" @click="select(tab)">{{ definitions[tab].name }}</button></div>
  <p v-if="notice" role="status">{{ notice }}</p>
  <div v-if="preview" class="veil"><section class="dialog" role="dialog" aria-modal="true" aria-label="观测原图" @keydown.esc="preview=undefined">
    <button autofocus @click="preview=undefined">← 返回影像列表</button><h2>{{ preview.title }} · 原图</h2>
    <img style="width:100%;max-height:65vh;object-fit:contain" :src="'/api/images/'+preview.id+'/original'" alt="观测原图"/>
  </section></div>
  <div v-if="review" class="veil"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="review-title">
    <h2 id="review-title">核对待撤除影像</h2><p>{{ review.title }} · {{ review.fields[0] }} · 观测 #{{ review.id }}</p>
    <img class="review-photo" :src="'/api/images/'+review.id+'/original'" alt="待审核的观测原图"/>
    <form @submit.prevent="confirmReview"><label>撤除原因<textarea v-model.trim="reason" required maxlength="500"></textarea></label>
      <p>确认后将删除这次观测及原图，重新计算该株的预警，并保留审核记录。</p>
      <p v-if="reviewError" role="alert">{{ reviewError }}</p><div class="row">
      <button type="button" :disabled="reviewing" @click="review=undefined">取消</button>
      <button :disabled="reviewing || !reason">确认撤除并重算</button></div>
    </form></section></div>
  <MemberAccess v-if="member" :key="member.id" :id="member.id" :name="member.title" :api="api"
    @close="member=undefined" @saved="member=undefined; notice='账号授权已保存'; load(result?.page)"/>
  <article>
    <button v-if="plant && catalogs.includes('plants')" @click="returnToPlants()">← 返回监测档案列表</button>
    <header><h2>{{ plant ? plant.title + '的影像' : definitions[kind].name }}</h2>
      <a v-if="kind==='groups' && manageRoles" :href="formLink('/admin/auth/group/add/')">新建角色组</a>
      <a v-if="kind==='users' && manageRoles" :href="formLink('/admin/auth/user/add/')">新建用户</a>
      <a v-if="kind==='shots'" :href="formLink('/admin/monitor/observation/reviews/')">影像审核记录</a>
    </header>
    <form class="row" @submit.prevent="applied=query.trim(); load()">
      <label>搜索<input type="search" v-model="query" :placeholder="definitions[kind].hint"/></label>
      <label v-if="kind==='shots'">质检筛选<select v-model="quality" @change="load()"><option value="">全部影像</option><option value="flagged">有质检说明</option></select></label>
      <button>查询</button>
      <button type="button" v-if="plant" @click="select('shots')">查看全部植物影像</button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p><p v-if="busy" role="status">正在查询…</p>
    <template v-if="result">
      <p>共 {{ result.total }} 条</p>
      <div v-if="result.rows.length" class="admin-scroll"><table><thead><tr><th v-for="c in definitions[kind].columns" :key="c">{{ c }}</th><th>操作</th></tr></thead>
      <tbody><tr v-for="r in result.rows" :key="r.id">
        <th>{{ r.title }}</th><td v-for="(v,i) in r.fields" :key="i">{{ v }}</td>
        <td><div class="admin-links"><a :href="formLink(r.url)">{{ kind==='users' ? '账号资料' : kind==='groups' ? '角色权限' : '查看详情' }}</a>
          <button v-if="r.editable_role" @click="member=r;notice=''">调整授权</button>
          <button v-if="kind==='plants'  && catalogs.includes('shots')" @click="select('shots',r)">查看影像</button>
          <a v-if="r.delete_url" :href="formLink(r.delete_url)">清理档案</a>
          <button v-if="kind==='shots'" @click="preview=r">查看原图</button>
          <button v-if="kind==='shots' && reviewShots && !r.is_base" @click="review=r;reason='';reviewError='';notice=''">审核撤除</button></div></td>
      </tr></tbody></table></div>
      <p v-else>没有符合条件的记录。</p>
      <div v-if="result.pages>1" class="row"><button :disabled="result.page===1" @click="load(result.page-1)">上一页</button>
        第 {{ result.page }} / {{ result.pages }} 页 <button :disabled="result.page===result.pages" @click="load(result.page+1)">下一页</button></div>
    </template>
  </article>
</section>
</template>
<style scoped>
.review-photo{display:block;width:100%;height:clamp(7rem,30vh,22rem);object-fit:contain;background:#eff2eb}
.admin-directory header,.admin-links{display:flex;align-items:center;justify-content:space-between;gap:.8rem;flex-wrap:wrap}
.admin-directory button[aria-pressed=true]{background:#244c39;color:white}
.admin-directory form{align-items:end;margin:1rem 0}.admin-scroll{overflow-x:auto}.admin-scroll table{width:100%;min-width:38rem}.admin-links{justify-content:start}.admin-links button{padding:.25rem .5rem}
</style>
