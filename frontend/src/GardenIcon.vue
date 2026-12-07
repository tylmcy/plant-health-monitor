<script setup lang="ts">
// 共用线性图标保留相邻文字标签，适配窄屏导航与状态摘要。
const paths: Record<string,string> = {
  leaf:"M4 19C1 9 9 4 20 3c1 11-3 18-13 16M4 21 15 10",
  权限管理:"M12 2 3 6v6c0 5 5 8 9 10 4-2 9-5 9-10V6z M8 12l3 3 5-6",
  数据管理:"M3 6h7l2 3h9v11H3z",
  管理工作台:"M3 4h18v13H3z M8 21h8 M12 17v4",
  档案:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  消息:"M5 16h14l-2-3V9a5 5 0 0 0-10 0v4z M10 19a2 2 0 0 0 4 0",
  个人中心:"M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 6 0 0 1 16 0v2",
  统计:"M4 3v17h17 M8 16v-4 M13 16V6 M18 16V9",
  risk:"M12 3 2 20h20z M12 9v5 M12 16v1",
  pulse:"M2 12h5l3-7 4 14 3-7h5",
  clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2",
};
defineProps<{name:string}>();
</script>
<template><svg aria-hidden="true" class="garden-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path :d="paths[name]"/></svg></template>
