/**
 * 正文版本哈希（Chapter 级写入 Epoch 的服务端 CAS 凭据）。
 *
 * 与后端 `services/workflows/short_story/state.content_hash` 同口径：
 * sha256(content_text or "")，空稿（库里是 NULL）按空串哈希。
 * 用途：稿纸旧失败保存重试时带 `base_content_hash`，服务端只在库内正文仍是该版本时
 * 落盘——故事画布采纳/亲笔落稿或另一窗口写过新稿 → 409，旧载荷不得覆盖新稿。
 * 无 SubtleCrypto（非安全上下文）时返回 null：调用方退化为不带凭据的旧行为。
 */
export async function sha256Hex(text: string | null | undefined): Promise<string | null> {
  const value = text ?? ''
  const subtle = globalThis.crypto?.subtle
  if (!subtle) return null
  const data = new TextEncoder().encode(value)
  const digest = await subtle.digest('SHA-256', data)
  return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, '0')).join('')
}
