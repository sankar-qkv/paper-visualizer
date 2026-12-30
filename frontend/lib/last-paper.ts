// Which paper was opened last. A cookie, because then the server knows it too and the library does not jump.
export const LAST_PAPER = "papermotion_last_paper";
const DAYS = 30;

export function rememberPaper(id: string) {
  document.cookie = `${LAST_PAPER}=${id}; path=/; max-age=${DAYS * 24 * 60 * 60}; samesite=lax`;
}
