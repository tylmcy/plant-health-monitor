import {createApp, h} from "vue";
import WorkspaceHeader from "./WorkspaceHeader.vue";
import {destinations, sectionsFor, sectionFor} from "./adminNavigation";

// 服务端继续渲染和校验表单，页首使用与工作台完全相同的导航组件。
const mount = document.getElementById("workspace-navigation");
if (mount) {
  // 资料内的历史、密码、删除与只读关闭入口沿用同一来源列表。
  const back = document.querySelector<HTMLAnchorElement>(".workspace-return a");
  const origin = new URLSearchParams(location.search).get("origin_list");
  if (back) {
    for (const link of Array.from(document.querySelectorAll<HTMLAnchorElement>("a.closelink"))) link.href = back.href;
    if (origin) {
      for (const link of Array.from(document.querySelectorAll<HTMLAnchorElement>("#content a[href]"))) {
        const url = new URL(link.href);
        if (url.origin===location.origin && /\/(history|password|delete|change)\/$/.test(url.pathname) && url.pathname.startsWith("/admin/")) {
          url.searchParams.set("origin_list",origin);
          link.href = url.href;
        }
      }
    }
  }
  fetch("/api/session").then(r=>r.json()).then(({user})=>{
    if (!user?.staff) return;
    createApp({render:()=>h(WorkspaceHeader,{
      user, page:sectionFor(mount.dataset.catalog || "home") || "管理工作台",
      sections:["管理工作台",...sectionsFor(user)],
      onNavigate:(name:string)=>location.assign("/?workspace="+destinations[name]),
    })}).mount(mount);
  }).catch(()=>{/* 会话读取失败时保留服务端的返回链接。 */});
}
