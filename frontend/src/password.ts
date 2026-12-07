export const newPasswordHint = "8 至 12 位，只能包含英文字母和数字，至少含一个字母。";

// 按 Unicode 码点计数，与 Django 的 len() 一致，保留粘贴原文以便修正。
export function passwordFormatError(value: string): string {
  if (!value) return "";
  const count = [...value].length;
  const issues: string[] = [];
  if (count < 8) issues.push("密码至少需要 8 位");
  if (count > 12) issues.push("密码最多允许 12 位");
  if (/[^A-Za-z0-9]/.test(value))
    issues.push("密码只能包含英文字母和数字");
  else if (/^[0-9]+$/.test(value))
    issues.push("密码不能是纯数字，请加入英文字母");
  return issues.length ? issues.join("；") + "。" : "";
}
