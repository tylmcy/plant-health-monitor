<script setup lang="ts">
import { onBeforeUnmount, ref } from "vue";
const defaultBox = [0.025, 0.025, 0.95, 0.95];
const confirmed = ref(false);
const frameMessage = ref("");
const preview = ref(""),
  box = ref([...defaultBox]),
  image = ref<HTMLImageElement>();
let anchor: number[] | null = null;
function choose(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  URL.revokeObjectURL(preview.value);
  preview.value = file ? URL.createObjectURL(file) : "";
  box.value = [...defaultBox];
  confirmed.value = false;
  frameMessage.value = "";
}
// 指针位置映射到原图比例，反向拖动同样有效。
function point(e: PointerEvent) {
  const r = image.value!.getBoundingClientRect();
  return [
    Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
    Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)),
  ];
}
function start(e: PointerEvent) {
  confirmed.value = false;
  anchor = point(e);
  (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
}
function move(e: PointerEvent) {
  if (!anchor) return;
  const p = point(e);
  box.value = [
    Math.min(p[0], anchor[0]),
    Math.min(p[1], anchor[1]),
    Math.abs(p[0] - anchor[0]),
    Math.abs(p[1] - anchor[1]),
  ];
}
// 框选结束才确认，误触和过小的区域需要重新选择。
function finish(e: PointerEvent) {
  if (!anchor) return;
  move(e);
  anchor = null;
  if (Math.min(box.value[2], box.value[3]) < 0.1) {
    box.value = [...defaultBox];
    frameMessage.value = "框选区域太小，请重新拖动。";
    return;
  }
  confirmed.value = true;
  frameMessage.value = "已选定枝叶区域，可再次拖动调整。";
}
onBeforeUnmount(() => URL.revokeObjectURL(preview.value));
</script>
<template>
  <label
    >选择照片<input
      type="file"
      name="image"
      accept="image/png,image/jpeg,image/webp"
      required
      @change="choose"
  /></label>
  <div v-if="preview">
    <p>请框住这一株的完整枝叶，避开其他盆栽、台面与窗框。</p>
    <div
      class="picker"
      @pointerdown="start"
      @pointermove="move"
      @pointerup="finish"
      @pointercancel="anchor = null"
    >
      <img ref="image" :src="preview" draggable="false" alt="待分析照片" /><i
        :style="{
          left: box[0] * 100 + '%',
          top: box[1] * 100 + '%',
          width: box[2] * 100 + '%',
          height: box[3] * 100 + '%',
        }"
      ></i>
    </div>
    <p v-if="frameMessage" role="status">{{ frameMessage }}</p>
    <label class="frame-confirm"><input type="checkbox" required v-model="confirmed" />使用当前取景框</label>
  </div>
  <input type="hidden" name="box" :value="JSON.stringify(box)" />
</template>

<style scoped>
.frame-confirm { display: flex; align-items: center; gap: 8px; }
.frame-confirm input { width: auto; }
</style>
