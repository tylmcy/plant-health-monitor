// 稳定的工作区地址供管理表单返回，目录名称由服务端再次校验权限。
export const destinations: Record<string,string> = {
  管理工作台:"home",权限管理:"users",数据管理:"plants",统计:"stats",账号设置:"account"
};
export function sectionsFor(account:any):string[] {
  const catalogs:string[] = account?.catalogs || [];
  return [
    ...(catalogs.some(k=>["users","groups"].includes(k)) ? ["权限管理"] : []),
    ...(catalogs.some(k=>["plants","shots"].includes(k)) ? ["数据管理"] : []),
    ...(account?.can_view_statistics ? ["统计"] : []),
  ];
}
export function sectionFor(key:string|null) {
  if(key==="groups") return "权限管理";
  if(key==="shots") return "数据管理";
  return Object.keys(destinations).find(name=>destinations[name]===key);
}
