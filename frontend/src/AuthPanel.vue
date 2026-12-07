<script setup lang="ts">
import { computed, ref } from "vue";

import { newPasswordHint, passwordFormatError } from "./password";

defineProps<{ busy: boolean; error: string }>();
const emit = defineEmits<{
  authenticate: [mode: "login" | "register", data: FormData];
  clearError: [];
}>();
const signup = ref(false);
const submitted = ref(false);
const name = ref("");
const password = ref("");
const visible = ref(false);
const accountInput = ref<HTMLInputElement>();
const passwordInput = ref<HTMLInputElement>();
const nameError = computed(() =>
  submitted.value && !name.value.trim() ? (signup.value ? "请输入用户名。" : "请输入登录账号。") : "",
);

const formatError = computed(() =>
  password.value ? passwordFormatError(password.value) : submitted.value ? "请输入密码。" : "",
);

function switchMode() {
  signup.value = !signup.value;
  password.value = "";
  visible.value = false;
  submitted.value = false;
  emit("clearError");
  accountInput.value?.focus();
}

function send() {
  submitted.value = true;
  emit("clearError");
  if (nameError.value) return accountInput.value?.focus();
  // 登录始终允许验证已有密码，避免新密码规则把历史账号挡在入口。
  if (!password.value || (signup.value && formatError.value))
    return passwordInput.value?.focus();
  const data = new FormData();
  data.set("name", name.value.trim());
  data.set("password", password.value);
  emit("authenticate", signup.value ? "register" : "login", data);
}
</script>

<template>
  <div class="auth-layout">
  <div class="auth-art"><div><h2>家庭绿植<br/>健康监测</h2><p>拍摄记录 · 健康趋势 · 养护提醒</p></div></div>
  <section class="auth-card" aria-labelledby="auth-title">

    <h1 id="auth-title">{{ signup ? "注册植序账号" : "账号登录" }}</h1>
    <form
      novalidate
      @submit.prevent="send"
      @input="emit('clearError')"
      :aria-busy="busy"
    >
      <div class="field">
        <label for="auth-name">{{ signup ? "用户名" : "登录账号" }}</label>
        <input
          id="auth-name"
          ref="accountInput"
          v-model="name"
          name="name"
          required
          maxlength="150"
          autocomplete="username"
          autocapitalize="none"
          :placeholder="signup ? '请输入用户名，可重名' : '请输入登录账号'"
          :aria-invalid="!!nameError"
          aria-describedby="name-feedback"
        />
        <div id="name-feedback" class="feedback" aria-live="polite">
          {{ nameError }}
        </div>
      </div>
      <div class="field">
        <label for="auth-password">密码</label>
        <div class="password-box">
          <input
            id="auth-password"
            ref="passwordInput"
            v-model="password"
            name="password"
            :type="visible ? 'text' : 'password'"
            required
            :autocomplete="signup ? 'new-password' : 'current-password'"
            :placeholder="signup ? '请设置密码' : '请输入密码'"
            :aria-invalid="!!formatError"
            aria-describedby="password-feedback"
          />
          <button
            class="reveal"
            type="button"
            :aria-label="visible ? '隐藏密码' : '显示密码'"
            @click="visible = !visible"
          >
            {{ visible ? "隐藏" : "显示" }}
          </button>
        </div>
        <div
          id="password-feedback"
          aria-live="polite"
          :class="formatError ? 'feedback' : 'hint'"
        >
          {{
            formatError ||
            (signup ? newPasswordHint : "")
          }}
        </div>
      </div>
      <p v-if="error" role="alert" class="server-error">{{ error }}</p>
      <button class="primary" type="submit" :disabled="busy">
        {{
          busy
            ? signup
              ? "正在注册…"
              : "正在登录…"
            : signup
              ? "注册并登录"
              : "登录"
        }}
      </button>
    </form>
    <p class="switch">
      {{ signup ? "已有账号？" : "还没有账号？" }}
      <button type="button" :disabled="busy" @click="switchMode">
        {{ signup ? "返回登录" : "注册账号" }}
      </button>
    </p>
  </section></div>
</template>

<style scoped>
.auth-card {
  width: min(100%, 420px);
  margin: clamp(0px, 6vh, 64px) auto 0;
  border: 1px solid #cbd5cb;
  border-radius: 20px;
  background: #fffefa;
  padding: clamp(24px, 5vw, 42px);
  box-shadow: 0 16px 48px #183c2a0e;
}
.auth-card h1 {
  font-family: inherit;
  font-size: 27px;
  font-weight: 650;
  letter-spacing: 0.02em;
  text-align: center;
  margin: 18px 0 30px;
}
.auth-card form {
  gap: 18px;
}
.field {
  display: grid;
  gap: 7px;
}
.field label {
  font-size: 14px;
  font-weight: 600;
}
.field input {
  border-radius: 8px;
  min-height: 46px;
  padding: 10px 12px;
}
.field input:focus {
  outline: 2px solid #397458;
  outline-offset: 1px;
}
.field input[aria-invalid="true"] {
  border-color: #a74936;
}
.password-box {
  position: relative;
}
.password-box input {
  padding-right: 60px;
}
.reveal,
.switch button {
  border: 0;
  background: transparent;
  color: #286649;
  font-weight: 600;
  font-size: 14px;
}
.reveal {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  padding: 8px;
}
.feedback,
.hint {
  font-size: 13px;
  line-height: 1.55;
}
.feedback,
.server-error {
  color: #983724;
}
.feedback:empty,
.hint:empty {
  display: none;
}
.hint {
  color: #5b685e;
}
.server-error {
  padding: 10px 12px;
  margin: 0;
  border-radius: 6px;
  background: #fbebe6;
}
.primary {
  min-height: 46px;
  font-weight: 600;
  border-radius: 8px;
}
.switch {
  text-align: center;
  font-size: 14px;
  margin: 24px 0 0;
  border-top: 1px solid #e1e6dd;
  padding-top: 18px;
}
.switch button {
  padding: 6px;
}
</style>
