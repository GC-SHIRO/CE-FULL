#!/usr/bin/env bash
# PostToolUse hook: when a frontend UI file in CompoundEye/ is edited,
# inject a Design.md cross-check reminder back into Claude's context.
#
# Triggers on:
#   - CompoundEye/app/**/*.tsx
#   - CompoundEye/src/**/*.tsx
#   - CompoundEye/src/theme/*.ts
# Excludes:
#   - any path containing node_modules
#   - any *.test.* file
#
# Output: JSON with hookSpecificOutput.additionalContext (no jq required).

set -u

INPUT=$(cat)

# Extract tool_input.file_path from the stdin JSON.
# Works without jq — assumes the path contains no literal double-quote.
FILE_PATH=$(printf '%s' "$INPUT" \
  | grep -oE '"file_path"[[:space:]]*:[[:space:]]*"[^"]*"' \
  | head -1 \
  | sed -E 's/.*"file_path"[[:space:]]*:[[:space:]]*"(.*)"/\1/')

[ -z "$FILE_PATH" ] && exit 0

# Normalize Windows backslashes to forward slashes for pattern matching.
NORM=$(printf '%s' "$FILE_PATH" | tr '\\' '/')

# Exclude node_modules and test files outright.
case "$NORM" in
  *node_modules*) exit 0 ;;
  *.test.ts|*.test.tsx|*.spec.ts|*.spec.tsx) exit 0 ;;
esac

# Match the UI surface only.
MATCH=0
case "$NORM" in
  */CompoundEye/app/*.tsx)        MATCH=1 ;;
  */CompoundEye/src/*.tsx)        MATCH=1 ;;
  */CompoundEye/src/theme/*.ts)   MATCH=1 ;;
esac

[ "$MATCH" -ne 1 ] && exit 0

# Relative path for display.
REL="${NORM#*/CompoundEye/}"

# Emit additionalContext as JSON. Heredoc keeps escaping sane.
cat <<EOF
{
  "hookSpecificOutput": {
    "hookEventName": "PostToolUse",
    "additionalContext": "[Design.md 守卫] 刚才修改了前端 UI 文件 \`CompoundEye/${REL}\`。在结束本轮工作之前必须：\n\n1. 读取 \`F:/CODE/Playground/CE/Design.md\`，按下面六项对照本次修改：\n   - 圆角 borderRadius 全部落在刻度 {8, 10, 14, 16, 18, 22, 23, 24, 999} 内；\n   - 颜色仅来自 \`getPalette(mode)\` 返回的 token，不得新增内联 hex（已在 token 表中声明的语义色除外）；\n   - 字体 \`CinzelBlack\` 仅用于品牌字标 / Hero 空状态 / 助手角色名 / 顶栏标题；正文、按钮、表单 label 必须使用系统默认 sans；\n   - 间距 padding / margin / gap 取自 {4,6,8,10,12,14,16,18,20,22,24,28,32}（4 的倍数刻度）；\n   - 阴影只出现在顶栏 / 侧栏 / Composer / 模态 / 抽屉 / hover 抬升按钮；卡片静态状态不得加阴影；\n   - 动效时长 ≤ 400ms 且位移 ≤ 4px（loader 旋转/流光除外）。\n\n2. 如果本次修改引入了新的设计模式、新的 token、新的圆角档位、新的字体使用范围、新的组件形态——**必须同步更新 Design.md 对应章节**，并在对照清单中说明 \"为何需要新增\"。\n\n3. 在本轮回复结尾，必须输出以下格式的 **Design.md 对照清单**：\n   \`\`\`\n   Design.md 对照清单（CompoundEye/${REL}）\n   - 圆角：通过 / 违规：<位置与值>\n   - 颜色：通过 / 违规：<位置与 hex>\n   - 字体：通过 / 违规：<位置>\n   - 间距：通过 / 违规：<位置与值>\n   - 阴影：通过 / 违规：<位置>\n   - 动效：通过 / 违规：<位置与参数>\n   - Design.md 是否需要更新：否 / 是（已更新 §<章节>）\n   \`\`\`\n\n4. 若发现违规但本轮不修复，必须在用户面前明确说明 \"哪一处违规、未修复的原因\"，不得静默通过。"
  }
}
EOF
