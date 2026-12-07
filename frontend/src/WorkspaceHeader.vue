<script setup lang="ts">
import GardenIcon from "./GardenIcon.vue";
// Vue 工作台和服务端详情页共用此导航，角色入口始终来自当前会话。
defineProps<{user:any; page:string; sections:string[]; unread?:boolean}>();
defineEmits<{navigate:[name:string]}>();
</script>
<template>
<header class="workspace-header">
  <a href="/" class="identity" @click.prevent="$emit('navigate',user?.staff?'管理工作台':'档案')"><i><GardenIcon name="leaf"/></i><span>植序<small>家庭绿植监测</small></span></a>
  <nav v-if="user" aria-label="主导航"><button v-for="n in sections" :key="n" :aria-current="(page===n || (page==='详情' && n==='档案'))?'page':undefined" @click="$emit('navigate',n)"><GardenIcon :name="n"/>{{n}}<sup v-if="n==='消息' && unread" aria-label="有未读消息">●</sup></button></nav>
  <button v-if="user" class="account" aria-label="账号设置" :aria-current="page==='账号设置'?'page':undefined" @click="$emit('navigate','账号设置')">
    <span><img v-if="user.avatar" :src="user.avatar" alt=""/>{{ user.avatar ? '' : (user.display || user.name).slice(0,1) }}</span><b>{{user.display || user.name}}</b></button>
</header>
</template>
<style scoped>
.workspace-header{box-sizing:border-box;display:flex;align-items:center;padding:20px clamp(20px,4vw,68px);background:white;color:#183c30;border-bottom:1px solid #dce2d8;font-family:"DM Sans","PingFang SC",sans-serif}
.workspace-header:has(nav){height:100vh;position:sticky;top:0;align-self:start;flex-direction:column;align-items:stretch;justify-content:flex-start;padding:34px 17px;gap:44px;border:0;border-right:1px solid #dce2d8}
.identity,.identity:visited{display:flex;align-items:center;gap:12px;color:#183c30;font-weight:700;text-decoration:none;letter-spacing:.02em;font-size:27px;line-height:1.1}
.identity i,.account span{display:grid;place-items:center;flex:none}.identity i{background:#234e3a;color:#e7f3ca;border-radius:13px;width:42px;height:42px}
.identity svg{width:26px;height:26px}.identity small{font-weight:500;line-height:1.6;display:block;font-size:11px;color:#5e7166;letter-spacing:.1em;margin-top:5px}
nav{display:grid;gap:7px}button{cursor:pointer;font:inherit;color:#53665b;background:white;border:0;border-radius:10px;display:flex;align-items:center;text-align:left}
nav button{gap:12px;font-size:15px;font-weight:600;min-height:46px;padding:9px 15px}
nav svg{width:20px;height:20px}button:hover,button[aria-current=page]{background:#e7efdf;color:#234a35}sup{color:#ae501c}
.account{margin-top:auto;gap:10px;font-size:13px;padding:8px}.account span{border-radius:50%;width:33px;height:33px;background:#e2e9d2}.account img{border-radius:50%;width:100%;height:100%;object-fit:cover}
@media(max-width:1000px){.workspace-header:has(nav){padding:25px 12px}}
@media(max-width:760px){.workspace-header,.workspace-header:has(nav){position:static;height:auto;flex-direction:row;align-items:center;justify-content:space-between;padding:14px 18px;border:0;border-bottom:1px solid #dce2d8;gap:10px}.identity{font-size:22px}.identity i{width:37px;height:37px}.account{margin:0}.workspace-header nav{position:fixed;bottom:0;left:0;right:0;z-index:3;background:white;border-top:1px solid #dce2d8;display:flex;justify-content:space-evenly;gap:0;padding:5px 5px max(5px,env(safe-area-inset-bottom))}nav button{display:grid;justify-items:center;gap:3px;font-size:11px;padding:5px 12px;min-height:44px}}
</style>
