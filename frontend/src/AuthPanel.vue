<script setup lang="ts">
import { computed, ref } from "vue";

import { newPasswordHint, passwordFormatError } from "./password";

const props = defineProps<{
  busy: boolean;
  error: string;
  totp?: {
    stage: "setup" | "verify";
    account: string;
    secret?: string;
    uri?: string;
    qr?: string;
  } | null;
  recoveryCodes?: string[];
}>();
const emit = defineEmits<{
  authenticate: [mode: "login" | "register", data: FormData];
  verify: [data: FormData];
  continue: [];
  cancel: [];
  clearError: [];
}>();
const signup = ref(false);
const submitted = ref(false);
const name = ref("");
const password = ref("");
const code = ref("");
const codeError = ref("");
const visible = ref(false);
const setup = computed(() => props.totp?.stage === "setup");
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

function sendCode() {
  codeError.value = "";
  if (!code.value.trim()) {
    codeError.value = "请输入验证码或恢复码。";
    return;
  }
  emit("clearError");
  const data = new FormData();
  data.set("code", code.value.trim());
  emit("verify", data);
}

function cancelCode() {
  code.value = "";
  codeError.value = "";
  emit("clearError");
  emit("cancel");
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
  <section v-if="recoveryCodes?.length" class="auth-card" aria-labelledby="recovery-title">
    <h1 id="recovery-title">保存一次性恢复码</h1>
    <p class="totp-copy">
      管理员账号已绑定二次验证。以下恢复码只显示这一次，请离线保存；每张只能使用一次，用于验证器丢失时登录。
    </p>
    <ol class="recovery-codes">
      <li v-for="item in recoveryCodes" :key="item">{{ item }}</li>
    </ol>
    <button class="primary" type="button" :disabled="busy" @click="emit('continue')">
      {{ busy ? "正在进入…" : "我已保存，进入工作台" }}
    </button>
  </section>
  <section v-else-if="totp" class="auth-card" aria-labelledby="totp-title">
    <h1 id="totp-title">{{ setup ? "绑定管理员验证器" : "管理员二次验证" }}</h1>
    <template v-if="setup">
      <p class="totp-copy">请用验证器 App 扫描二维码，或手动输入密钥。</p>
      <img v-if="totp.qr" class="totp-qr" :src="totp.qr" alt="管理员验证器二维码" />
      <p class="totp-secret">密钥：<code>{{ totp.secret }}</code></p>
      <p class="totp-uri">手动添加地址：<code>{{ totp.uri }}</code></p>
    </template>
    <p v-else class="totp-copy">
      账号 {{ totp.account }} 需要二次验证。请输入验证器显示的 6 位验证码，或使用一次性恢复码。
    </p>
    <form novalidate @submit.prevent="sendCode" @input="emit('clearError')" :aria-busy="busy">
      <div class="field">
        <label for="totp-code">验证码或恢复码</label>
        <input
          id="totp-code"
          v-model="code"
          name="code"
          required
          maxlength="40"
          autocomplete="one-time-code"
          spellcheck="false"
          placeholder="6 位验证码或恢复码"
          :aria-invalid="!!codeError"
          aria-describedby="totp-feedback"
        />
        <div id="totp-feedback" class="feedback" aria-live="polite">{{ codeError }}</div>
      </div>
      <p v-if="error" role="alert" class="server-error">{{ error }}</p>
      <button class="primary" type="submit" :disabled="busy">
        {{ busy ? "正在验证…" : setup ? "验证并绑定" : "验证" }}
      </button>
    </form>
    <p v-if="setup" class="hint">首次绑定后会显示 10 个一次性恢复码，请妥善保存。</p>
    <p class="switch">
      <button type="button" :disabled="busy" @click="cancelCode">返回登录</button>
    </p>
  </section>
  <section v-else class="auth-card" aria-labelledby="auth-title">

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
.totp-qr {
  display: block;
  width: min(100%, 220px);
  height: auto;
  margin: 0 auto 18px;
  border: 1px solid #e1e6dd;
  border-radius: 10px;
}
.totp-copy {
  font-size: 14px;
  line-height: 1.7;
  color: #4f5d53;
  margin: 0 0 18px;
}
.totp-secret,
.totp-uri {
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  margin: 0 0 12px;
}
.totp-secret code,
.totp-uri code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  background: #f1f5ef;
  border-radius: 4px;
  padding: 2px 5px;
}
.recovery-codes {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0 0 22px;
  padding: 0;
  list-style: none;
}
.recovery-codes li {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 14px;
  text-align: center;
  padding: 9px 6px;
  border: 1px dashed #b8c7b7;
  border-radius: 7px;
  background: #f8faf7;
}
</style>
