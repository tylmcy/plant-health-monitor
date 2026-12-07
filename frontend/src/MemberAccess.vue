<script setup lang="ts">
import {onMounted, ref} from "vue";
type State = {staff:boolean; active:boolean; groups:number[]};
const props = defineProps<{id:number; name:string; api:(path:string,form?:FormData)=>Promise<any>}>();
const emit = defineEmits<{close:[]; saved:[]}>();
const previous = ref<State>(), draft = ref<State>(), roles = ref<{id:number;name:string}[]>([]);
const busy = ref(false), error = ref("");
const url = "management/users/"+props.id+"/access";
// 保存打开表单时的快照，服务端在其他管理员已变更角色时拒绝覆盖。
onMounted(async () => {
  try {
    const data = await props.api(url);
    previous.value = data.state;
    draft.value = {...data.state,groups:[...data.state.groups]};
    roles.value = data.roles;
  } catch(e) { error.value = (e as Error).message; }
});
async function save() {
  if (!draft.value || busy.value) return;
  busy.value=true;
  error.value="";
  const f=new FormData();
  f.set("previous",JSON.stringify(previous.value));
  f.set("staff",draft.value.staff?"1":"0");
  f.set("active",draft.value.active?"1":"0");
  for(const id of draft.value.groups) f.append("groups",String(id));
  try { await props.api(url,f); emit("saved"); }
  catch(e) { error.value=(e as Error).message; }
  finally {busy.value=false;}
}
</script>
<template><article><button :disabled="busy" @click="emit('close')">← 返回用户账号列表</button><h2>调整授权 · {{ name }}</h2>
<form v-if="draft" @submit.prevent="save">
<label>账号身份<select v-model="draft.staff"><option :value="false">普通用户</option><option :value="true">管理员</option></select></label>
<label>账号状态<select v-model="draft.active"><option :value="true">启用</option><option :value="false">停用</option></select></label>
<fieldset><legend>角色组</legend><label v-for="r in roles" :key="r.id"><input type="checkbox" v-model="draft.groups" :value="r.id"/> {{r.name}}</label>
<p v-if="!roles.length">尚无角色组，可在「角色与权限」中新建。</p></fieldset>
<p>管理员可进入工作台，具体操作由角色组和账号权限决定。</p>
<button :disabled="busy">保存授权</button></form>
<p v-if="error" role="alert">{{error}}</p></article></template>
