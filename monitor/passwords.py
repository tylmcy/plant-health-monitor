from django.core.exceptions import ValidationError


class PasswordFormatValidator:
    """注册、改密和后台设置密码共用用户指定的三项格式要求。"""

    def validate(self, password, user=None):
        errors = []
        if len(password) < 8:
            errors.append("密码至少需要 8 位。")
        if len(password) > 12:
            errors.append("密码最多允许 12 位。")
        if not password.isascii() or not password.isalnum():
            errors.append("密码只能包含英文字母和数字。")
        elif password.isdigit():
            errors.append("密码不能是纯数字，请加入英文字母。")
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return "密码为 8 至 12 位，只能包含英文字母和数字，至少含一个字母。"
