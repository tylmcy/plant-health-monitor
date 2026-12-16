<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import ScoreBreakdown from "./ScoreBreakdown.vue";
import GardenIcon from "./GardenIcon.vue";
import ObservationCompare from "./ObservationCompare.vue";
import PlantCare from "./PlantCare.vue";
import CareHistory from "./CareHistory.vue";
import AlertEvidence from "./AlertEvidence.vue";
import Picker from "./Picker.vue";
import AuthPanel from "./AuthPanel.vue";
import WorkspaceHeader from "./WorkspaceHeader.vue";
import { destinations, sectionsFor, sectionFor } from "./adminNavigation";
import AdminDirectory from "./AdminDirectory.vue";
import AdminOverview from "./AdminOverview.vue";
import PlatformStatistics from "./PlatformStatistics.vue";
import Trend from "./Trend.vue";

import { newPasswordHint, passwordFormatError } from "./password";
const newPassword = ref("");
const changePasswordError = computed(() => passwordFormatError(newPassword.value));

const titles: Record<string, string> = {
  new: "建立绿植档案",
  photo: "上传观测",
  base: "更换健康基线",
  edit: "编辑档案",
  delete: "删除档案",
};
const emptyForm = () => new FormData();
const user = ref<any>(null),
  plants = ref<any[]>([]),
  inbox = ref<any>({ messages: [], recent: 0 });
const totp = ref<any>(null);
const recoveryCodes = ref<string[]>([]);
const detail = ref<any>(null),
  selected = ref<number>(),
  report = computed(() =>
    detail.value?.shots.find((s: any) => s.id === selected.value),
  );
// 导航按当前会话可读取的目录组成，具体写操作由 Django 再次授权。
const adminSections = computed(() => sectionsFor(user.value));
const page = ref("档案"),
  panel = ref(""),
  error = ref(""),
  busy = ref(false),
  ready = ref(false);
const p = computed(() => detail.value?.plant),
  baseline = computed(() =>
    detail.value?.shots.find((s: any) => s.id === report.value?.ref),
  );
// 最新评分始终来自当前基线下的有效观测，浏览历史报告时不会改变。
const latestScored = computed(() =>
  p.value?.base == null ? undefined : detail.value.shots.findLast(
    (s: any) => s.ref === p.value.base && s.score !== null
  ),
);
const currentBase = computed(() =>
  detail.value?.shots.find((s: any) => s.id === p.value?.base),
);
// 只比较同一基线下的相邻有效观测，补拍和重拍不会混入。
const previous = computed(() =>
  detail.value?.shots
    .filter(
      (s: any) =>
        s.ref === report.value?.ref &&
        s.score !== null &&
        s.taken < report.value?.taken,
    )
    .at(-1),
);
const risk = computed(
  () => plants.value.filter((p) => ["严重", "关注"].includes(p.level)).length,
);
const taskTypes = {
  review: {label: "待查看预警", action: "查看预警"},
  followup: {label: "待复测", action: "拍照复测"},
  capture: {label: "到期拍摄", action: "上传照片"},
} as const;
type TaskType = keyof typeof taskTypes;
// 以处置优先，其次复测，最后按计划日期安排常规拍摄。
const careTasks = computed(() => (Object.keys(taskTypes) as TaskType[]).flatMap(type =>
  plants.value.filter(plant => plant.task === type)
    .sort((a,b) => a.due.localeCompare(b.due))
    .map(plant => ({...plant, ...taskTypes[type]}))
));
async function startCareTask(plant: {id: number; task: TaskType}) {
  await work(async () => {
    await show(plant.id);
    if (plant.task === "review") {
      requestAnimationFrame(() => document.getElementById("plant-alerts")?.scrollIntoView({block:"start"}));
    } else {
      open("photo");
    }
  });
}
const keys = ["yellow", "brown", "cover"],
  labels: Record<string, string> = {
    yellow: "黄化比例",
    brown: "褐变比例",
    cover: "冠层覆盖",
  };
const date = (v: string) =>
  new Date(v).toLocaleString("zh-CN", { hour12: false });
const now = () => {
  const d = new Date();
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
};
const img = (id: number, k = "original") => "/api/images/" + id + "/" + k;
// 所有写操作使用当前会话的 CSRF 令牌，登录轮换后重新读取 cookie。
async function api(path: string, form?: FormData, method?: string) {
  const resp = await fetch("/api/" + path, {
    method: method || (form ? "POST" : "GET"),
    body: form,
    headers: {
      "X-CSRFToken": decodeURIComponent(
        document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || "",
      ),
    },
  }).catch(() => {
    // 浏览器的网络异常可能只有 “Load failed”，给出可操作的连接说明。
    throw Error("无法连接本地服务，请确认程序已启动，然后重试。");
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw Error(data.error || "请求失败，请检查权限并刷新重试。");
  return data;
}
async function load() {
  const session = await api("session");
  const nextUser = session.user;
  if (nextUser && !nextUser.staff) {
    const [plantData, inboxData] = await Promise.all([
      api("plants"),
      api("inbox"),
    ]);
    plants.value = plantData.plants;
    inbox.value = inboxData;
  }
  // 账号、植株与消息都就绪后再切换界面，避免登录后页面先出现再被导航重置。
  user.value = nextUser;
}
async function work(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function show(id: number, shot?: number) {
  detail.value = await api("plants/" + id);
  selected.value = shot ?? detail.value.shots.at(-1)?.id;
  page.value = "详情";
  window.scrollTo(0, 0);
  panel.value = "";
}
function nav(name: string) {
  if (user.value?.staff && name !== page.value) {
    const key = destinations[name];
    if (key) history.replaceState(null, "", "/?workspace=" + key);
  }
  newPassword.value = "";
  page.value = name;
  window.scrollTo(0, 0);
  panel.value = "";
  error.value = "";
  if (name === "消息")
    work(async () => {
      inbox.value = await api("inbox");
    });

}
function open(name: string) {
  panel.value = name;
  error.value = "";
}
// 只恢复本站后台书签。管理员的具体操作权限仍由后台逐页校验。
function enterWorkspace() {
  const home = user.value.staff ? "管理工作台" : "档案";
  const query = new URLSearchParams(window.location.search);
  const next = query.get("next");
  if (next !== null) {
    window.history.replaceState(null, "", "/");
    if (user.value.staff && next.startsWith("/admin/")) {
      const target = new URL(next, window.location.origin);
      if (target.origin === window.location.origin && target.pathname.startsWith("/admin/") && target.pathname !== "/admin/login/") {
        window.location.replace(target.href);
        return;
      }
    }
  }
  const target = sectionFor(query.get("workspace"));
  if (user.value.staff && target && [...adminSections.value, "账号设置"].includes(target)) {
    page.value = target;
    return;
  }
  nav(home);
}
// 登录和注册共用会话刷新，错误交给当前表单显示。
async function authenticate(mode: "login" | "register", data: FormData) {
  await work(async () => {
    const result = await api("account/" + mode, data);
    if (result.totp) {
      totp.value = result.totp;
      recoveryCodes.value = [];
      return;
    }
    totp.value = null;
    await load();
    if (!user.value) throw Error("会话未能保存，请允许本站使用 Cookie 后重试。");
    enterWorkspace();
  });
}
async function verifyTotp(data: FormData) {
  await work(async () => {
    const result = await api("account/totp", data);
    totp.value = null;
    if (result.recovery_codes?.length) {
      recoveryCodes.value = result.recovery_codes;
      return;
    }
    recoveryCodes.value = [];
    await load();
    if (!user.value) throw Error("会话未能保存，请允许本站使用 Cookie 后重试。");
    enterWorkspace();
  });
}
async function finishRecovery() {
  await work(async () => {
    recoveryCodes.value = [];
    await load();
    if (!user.value) throw Error("会话未能保存，请允许本站使用 Cookie 后重试。");
    enterWorkspace();
  });
}
function cancelTotp() {
  totp.value = null;
  recoveryCodes.value = [];
  error.value = "";
}
// 头像更新独立提交，避免清空用户正在填写的账号资料。
function changeAvatar(event?: Event) {
  const form = event?.currentTarget as HTMLFormElement | undefined;
  const data = form ? new FormData(form) : undefined;
  work(async () => {
    await (data ? api("avatar", data) : api("avatar", undefined, "DELETE"));
    user.value = (await api("session")).user;
    form?.reset();
    panel.value = data ? "头像已保存" : "头像已移除";
  });
}
async function exportAccount() {
  await work(async () => {
    const resp = await fetch("/api/account/export", {
      credentials: "same-origin",
    }).catch(() => {
      throw Error("无法连接本地服务，请确认程序已启动，然后重试。");
    });
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      throw Error(data.error || "导出失败，请稍后重试。");
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "plant-export.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    panel.value = "已导出账号数据。";
  });
}
function deleteAccount(e: Event) {
  const form = e.target as HTMLFormElement;
  const data = new FormData(form);
  work(async () => {
    await api("account/delete", data);
    await load();
    detail.value = null;
    form.reset();
    nav("档案");
  });
}
async function submit(e: Event, op: string) {
  const form = e.target as HTMLFormElement;
  const f = new FormData(form);
  await work(async () => {
    if (op === "mail") {
      panel.value = (await api("account/mail", f)).message;
      return;
    }
    if (op === "profile") {
      const newInput = form.elements.namedItem("password") as HTMLInputElement;
      if (changePasswordError.value) {
        newInput.focus();
        return;
      }
      await api("account/profile", f);
      newPassword.value = "";
      (form.elements.namedItem("old") as HTMLInputElement).value = "";
      await load();
      panel.value = "已保存";
      return;
    }
    if (op === "new") {
      const r = await api("plants", f);
      await load();
      await show(r.id);
      return;
    }
    const id = p.value.id;
    if (op === "edit") await api("plants/" + id, f);
    else if (op === "action")
      await api("alerts/" + f.get("alert") + "/actions", f);
    else {
      if (op === "base") f.set("base", "1");
      const r = await api("plants/" + id + "/observations", f);
      await load();
      await show(id, r.id);
      return;
    }
    await load();
    await show(id);
  });
}
// 从个人历史打开对应观测，定位到该次报告。
function openHistoryReport(plant: number, shot: number) {
  work(async () => {
    await show(plant, shot);
    pick(shot);
  });
}
// 保存后刷新档案、工作台待办和养护时间线。
function saveCare(operation: "log" | "reminder", data: FormData) {
  work(async () => {
    const id = p.value.id;
    await api("plants/" + id + "/care/" + operation, data);
    await load();
    const reportId = selected.value;
    detail.value = await api("plants/" + id);
    selected.value = reportId;
    panel.value = operation === "log" ? "养护已记录" : "拍摄提醒已更新";
  });
}
function openCare(id: number) {
  work(async () => {
    await show(id);
    requestAnimationFrame(() => document.getElementById("plant-care")?.scrollIntoView());
  });
}
function pick(id: number) {
  selected.value = id;
  requestAnimationFrame(() =>
    document.getElementById("report")?.scrollIntoView({ behavior: "smooth" }),
  );
}
onMounted(async () => {
  await work(async () => {
    await load();
    if (user.value) enterWorkspace();
  });
  ready.value = true;
});
</script>
<template>
  <div class="app-shell" :class="{ signed: user }">
  <WorkspaceHeader :user="user" :page="page" :sections="user?.staff ? ['管理工作台', ...adminSections] : ['档案','消息','个人中心']"
    :unread="inbox.messages.some((m:any)=>!m.seen)" @navigate="nav"/>
  <main>
    <aside v-if="error && user" role="alert">{{ error }}</aside>
    <p v-if="!ready">正在读取档案…</p>
    <AuthPanel v-else-if="!user" :busy="busy" :error="error" :totp="totp" :recovery-codes="recoveryCodes"
      @authenticate="authenticate" @verify="verifyTotp" @continue="finishRecovery" @cancel="cancelTotp"
      @clear-error="error = ''" />
    <template v-else>
      <AdminOverview v-if="user.staff && page === '管理工作台'" :statistics="user.can_view_statistics"
        :sections="adminSections" :api="api" @navigate="nav"/>
      <AdminDirectory v-if="user.staff && ['权限管理','数据管理'].includes(page)" :section="page" @home="nav('管理工作台')" :catalogs="user.catalogs"
        :manage-roles="user.manage_roles" :review-shots="user.review_shots" :api="api"/>
      <section v-if="page === '档案'">
        <div class="garden-hero">
          <small>{{ new Intl.DateTimeFormat("zh-CN",{month:"long",day:"numeric",weekday:"long"}).format(new Date()) }}</small>
          <h1>绿植档案</h1>
          <p>{{ careTasks.length ? '今天有 ' + careTasks.length + ' 株植物需要跟进。' : plants.length ? '今天的养护任务已处理完毕。' : '从第一张基线照片开始记录。' }}</p>
          <button class="primary" @click="open('new')">＋ 建立档案</button>
        </div>
        <p v-if="user.name !== user.login_name" role="note">用户名 {{ user.name }} · 你的登录账号是 <strong>{{ user.login_name }}</strong>，请保存以便下次登录。</p>
        <div class="summary">
          <div>
            <GardenIcon name="leaf"/><span>在监测</span
            ><strong>{{ plants.length }} <small>株</small></strong>
          </div>
          <div>
            <GardenIcon name="risk"/><span>需要关注</span><strong>{{ risk }} <small>株</small></strong>
          </div>
          <div>
            <GardenIcon name="pulse"/><span>近 30 天新发预警</span
            ><strong>{{ inbox.recent }} <small>次</small></strong>
          </div>
        </div>
        <div class="workspace-grid">
        <section v-if="plants.length" class="care" aria-label="养护任务">
          <h2><GardenIcon name="clock"/>养护任务</h2>
          <p v-if="!careTasks.length">暂无到期拍摄、待复测或待查看的预警。</p>
          <ul v-else>
            <li v-for="task in careTasks" :key="task.id">
              <div><strong>{{ task.name }}</strong><span>{{ task.label }}</span>
                <small v-if="task.task === 'capture'">计划日期 {{ task.due }}</small>
              </div>
              <button :disabled="busy" :aria-label="task.name + ' ' + task.action" @click="startCareTask(task)">{{ task.action }}</button>
            </li>
          </ul>
        </section>
        <section class="collection"><h2>我的植物 <small>{{ plants.length }}</small></h2>
        <div class="cards">
          <button
            class="card"
            v-for="plant in plants"
            @click="work(() => show(plant.id))"
          >
            <img v-if="plant.base" :src="img(plant.base)" :alt="plant.name" />
            <div>
              <span class="tag" :data-level="plant.level">{{ plant.level }}</span>
              <h2>{{ plant.name }}</h2>
              <p>{{ plant.variety || "品种未填写" }}</p>
              <footer><span>最新评分 ↗</span><b>{{ plant.score ?? "—" }} <small>分</small></b></footer>
            </div>
          </button>
        </div>
        <p v-if="!plants.length" class="empty">
          还没有绿植档案。准备一张状态良好的照片，为第一株植物建立基线。
        </p>
        </section></div>
      </section>
      <section v-if="page === '详情' && p">
        <button @click="nav('档案')">← 全部档案</button>
        <div class="heading">
          <div>
            <small>{{ p.variety || "绿植档案" }}</small>
            <h1>{{ p.name }}</h1>
          </div>
          <button class="primary" @click="open('photo')">＋ 上传观测</button>
        </div>
        <div class="summary">
          <div>
            <span>最新评分</span><strong>{{ p.score ?? "—" }}</strong>
          </div>
          <div>
            <span>当前预警等级</span><strong>{{ p.level }}</strong
            ><small>{{ p.trend }}</small>
          </div>
          <div>
            <span>下次拍摄</span><b>{{ p.due }}</b
            ><small>每 {{ p.interval }} 天</small>
          </div>
        </div>
        <article aria-label="最新评分分析">
          <div class="heading">
            <div>
              <h2>最新评分分析</h2>
              <small v-if="latestScored">评估照片拍摄于 {{ date(latestScored.taken) }}</small>
            </div>
            <button v-if="latestScored" @click="pick(latestScored.id)">查看原图与报告</button>
          </div>
          <template v-if="latestScored">
            <ScoreBreakdown :shot="latestScored" :baseline="currentBase" :rules="detail.scoring_rules" />
            <p><small>当前评分与预警依据一致；平滑趋势仅在曲线中标为参考。</small></p>
          </template>
          <p v-if="!latestScored">当前基线下暂无有效评分。上传通过质检的观测照片后，即可查看各项得分。</p>
        </article>
        <div class="row">
          <button @click="open('edit')">编辑档案</button
          ><button @click="open('base')">更换基线</button
          ><button @click="open('delete')">删除档案</button>
        </div>
        <div class="detail-jumps" aria-label="档案内导航"><a href="#trend">趋势</a><a href="#comparison">双日对照</a><a v-if="report" href="#report">单次报告</a><a href="#plant-alerts">预警与复测</a><a href="#plant-care">日常养护</a></div>
        <article id="trend">
          <h2>健康变化曲线</h2>
          <Trend
            :shots="detail.shots"
            :actions="detail.actions"
            :routine-care="detail.routine_care"
            @pick="pick"
          />
        </article>
        <ObservationCompare id="comparison" :shots="detail.shots" @pick="pick" />
        <article id="report" v-if="report">
          <small>单次观测</small>
          <h2>
            {{
              report.base
                ? "健康基线"
                : report.reason
                  ? "待重拍"
                  : report.score + " 分 · 预警等级" + report.level
            }}
          </h2>
          <p>{{ date(report.taken) }} · {{ report.version }}</p>
          <p v-if="report.reason" role="status">
            {{ report.reason }} 本次保留上次有效评分。
            <button @click="open('photo')">重新拍摄</button>
            <button @click="nav('档案')">稍后再拍</button>
          </p>
          <p v-if="report.score !== null">
            <span v-if="previous"
              >{{ date(previous.taken) }} 为 {{ previous.score }} 分，本次
              {{ report.score }} 分。</span
            >
            {{ report.trend }} · 当前等级为{{ report.level }}
          </p>
          <div class="photos">
            <figure v-if="baseline">
              <a :href="img(baseline.id)" target="_blank"
                ><img :src="img(baseline.id)" alt="对应基线"
              /></a>
              <figcaption>对应健康基线</figcaption>
            </figure>
            <figure>
              <a :href="img(report.id)" target="_blank"
                ><img :src="img(report.id)" alt="拍摄原图"
              /></a>
              <figcaption>当次原图</figcaption>
            </figure>
            <figure v-if="!report.reason">
              <img :src="img(report.id, 'overlay')" alt="枝叶分割与颜色标记" />
              <figcaption>标记图 · 黄为黄化，紫为褐变</figcaption>
            </figure>
          </div>
          <ScoreBreakdown v-if="report.score !== null" :shot="report" :baseline="baseline" :rules="detail.scoring_rules" />
          <p v-if="report.score !== null"><small>评分与预警依据一致 · {{ report.version }}</small></p>
          <table v-if="report.base">
            <thead>
              <tr>
                <th>指标</th>
                <th>基线值</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="k in keys">
                <td>{{ labels[k] }}</td>
                <td>{{ report.metrics[k] }}%</td>
              </tr>
            </tbody>
          </table>
        </article>
        <article>
          <h2>历史影像</h2>
          <button
            class="record"
            v-for="s in [...detail.shots].reverse()"
            @click="pick(s.id)"
          >
            <span>{{ date(s.taken) }}</span><b>{{
              s.base ? "基线" : s.reason ? "待重拍" : s.score + " 分"
            }}</b>
          </button>
        </article>
        <article id="plant-alerts">
          <h2>预警与复测</h2>
          <p v-if="!detail.alerts.length">暂无预警事件。</p>
          <AlertEvidence v-for="alert in detail.alerts" :key="alert.id"
            :alert="alert" :shots="detail.shots" :actions="detail.actions" :busy="busy"
            @pick="pick" @capture="open('photo')" @save="submit($event, 'action')" />
          <p v-for="action in detail.actions.filter((a: any) => a.shot_id === null)" :key="action.id">
            {{ date(action.created) }} · {{ action.note }}（关联影像已移除）
          </p>
        </article>
        <PlantCare :key="p.id" :logs="detail.routine_care" :busy="busy" :interval="p.interval"
          :paused-until="p.reminders_paused_until" :today="now().slice(0, 10)" :current-time="now()"
          @save="saveCare" @interval="open('edit')" />
        <p v-if="panel === '养护已记录' || panel === '拍摄提醒已更新'" role="status">{{ panel }}</p>
      </section>
      <section v-if="page === '消息'">
        <h1>消息</h1>
        <button
          @click="
            work(async () => {
              await api('inbox', emptyForm());
              await load();
            })
          "
        >
          全部标为已读
        </button>
        <article v-for="m in inbox.messages">
          <small>{{ m.seen ? "已读" : "未读" }} · {{ date(m.created) }}</small>
          <h3>{{ m.text }}</h3>
          <button @click="work(() => show(m.plant_id))">查看档案</button>
        </article>
        <p v-if="!inbox.messages.length" class="empty">暂无拍摄提醒或预警。</p>
      </section>
      <section v-if="page === '个人中心'">
        <h1>个人中心</h1>
        <p>{{ plants.length }} 株在监测 · 近 30 天 {{ inbox.recent }} 次新发预警</p>
        <CareHistory :plants="plants" :api="api" @report="openHistoryReport" @care="openCare" />
      </section>
      <section v-if="page === '账号设置'">
        <button @click="nav(user.staff ? '管理工作台' : '档案')">← 返回{{ user.staff ? '管理工作台' : '绿植档案' }}</button>
        <h1>账号设置</h1>
        <article>
          <h2>头像</h2>
          <div class="avatar-editor">
            <span class="avatar-preview"><img v-if="user.avatar" :src="user.avatar" alt="当前头像" />{{ user.avatar ? "" : (user.display || user.name).slice(0,1) }}</span>
            <form @submit.prevent="changeAvatar($event)">
              <label>选择头像图片<input type="file" name="avatar" accept="image/jpeg,image/png,image/webp" required /></label>
              <small>JPEG、PNG 或 WebP，最大 5 MB。图片居中裁成方形。</small>
              <div class="row">
                <button type="submit" class="primary" :disabled="busy">保存头像</button>
                <button type="button" v-if="user.avatar" :disabled="busy" @click="changeAvatar()">移除头像</button>
              </div>
            </form>
          </div>
        </article>
        <article>
          <h2>账号资料</h2>
          <p>登录账号 <strong>{{ user.login_name }}</strong></p>
          <form @submit.prevent="submit($event, 'profile')">
            <label>昵称<input name="display" :value="user.display" /></label
            ><label
              >邮箱<input name="email" type="email" :value="user.email"
            /></label>
            <details>
              <summary>修改密码</summary>
              <label
                >原密码<input
                  type="password"
                  name="old"
                  autocomplete="current-password" /></label
              ><label
                >新密码<input
                  type="password"
                  name="password"
                  autocomplete="new-password"
                  v-model="newPassword"
                  :aria-invalid="!!changePasswordError"
                  aria-describedby="new-password-feedback"
              /></label>
              <small id="new-password-feedback" aria-live="polite" :class="{ 'invalid-password': changePasswordError }">
                {{ changePasswordError || newPasswordHint }}
              </small>
            </details>
            <button :disabled="busy">保存资料</button>
          </form>
          <h3>可选邮件提醒</h3>
          <form @submit.prevent="submit($event, 'mail')">
            <label
              >邮件设置<select name="operation">
                <option value="request">向已保存邮箱发送验证码</option>
                <option value="confirm">验证并开启投递</option>
                <option value="disable">关闭邮件</option>
              </select></label
            ><label
              >验证码<input
                name="code"
                inputmode="numeric"
                maxlength="6" /></label
            ><button :disabled="busy">应用邮件设置</button>
          </form>
          <h3>数据导出与账号删除</h3>
          <p>导出会下载你的档案、观测、评分报告、处置记录和影像清单；影像文件本身仍通过原页面查看。</p>
          <button type="button" :disabled="busy" @click="exportAccount">
            导出账号数据
          </button>
          <details>
            <summary>删除账号</summary>
            <p>删除后，绿植档案、影像、报告、处置和提醒将一并清除且不可恢复。</p>
            <form @submit.prevent="deleteAccount">
              <label
                >当前密码<input
                  type="password"
                  name="password"
                  autocomplete="current-password"
                  required /></label
              ><label
                >输入“删除账号”确认<input
                  name="confirm"
                  autocomplete="off"
                  placeholder="删除账号"
                  required /></label
              ><button type="submit" class="danger" :disabled="busy">
                永久删除账号
              </button>
            </form>
          </details>
          <p role="status">{{ panel }}</p>
        </article>
        <button
          @click="
            work(async () => {
              await api('account/logout', emptyForm());
              await load();
              detail = null;
              nav('档案');
            })
          "
        >
          退出登录
        </button>
      </section>
      <PlatformStatistics @home="nav('管理工作台')" v-if="user.can_view_statistics && page === '统计'" :api="api" />
      <div
        class="veil"
        v-if="['new', 'photo', 'base', 'edit', 'delete'].includes(panel)"
      >
        <section
          class="dialog"
          role="dialog"
          aria-modal="true"
          :aria-label="panel"
        >
          <div class="heading">
            <h2>{{ titles[panel] }}</h2>
            <button @click="open('')" :disabled="busy">关闭</button>
          </div>
          <aside v-if="error" role="alert">{{ error }}</aside>
          <div v-if="panel === 'delete'">
            <p>删除「{{ p.name }}」会同时清除照片、报告及处置记录。</p>
            <button
              :disabled="busy"
              @click="
                work(async () => {
                  await api('plants/' + p.id, undefined, 'DELETE');
                  await load();
                  nav('档案');
                })
              "
            >
              确认删除
            </button>
          </div>
          <form v-else :key="panel" @submit.prevent="submit($event, panel)">
            <template v-if="['new', 'edit'].includes(panel)"
              ><label
                >植物名称<input
                  name="name"
                  required
                  maxlength="80"
                  :value="panel === 'edit' ? p.name : ''" /></label
              ><label
                >品种<input
                  name="variety"
                  maxlength="100"
                  :value="panel === 'edit' ? p.variety : ''" /></label
              ><label
                >拍摄周期（天）<input
                  type="number"
                  name="interval"
                  min="1"
                  max="365"
                  :value="panel === 'edit' ? p.interval : 7"
                  required /></label
            ></template>
            <template v-if="panel !== 'edit'"
              ><figure v-if="panel === 'photo'">
                <img class="reference" :src="img(p.base)" />
                <figcaption>参照基线，保持相近光照、角度和距离</figcaption>
              </figure>
              <p v-else>选择状态良好的照片作为健康基线。</p>
              <Picker /><label
                >拍摄时间<input
                  type="datetime-local"
                  name="taken"
                  step="1"
                  :value="now()"
                  required /></label></template
            ><button class="primary" :disabled="busy">
              {{ busy ? "处理中…" : "保存" }}
            </button>
          </form>
        </section>
      </div>
    </template>
  </main>
  </div>
</template>
