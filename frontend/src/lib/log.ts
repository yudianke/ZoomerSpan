/** Console logging with the shared [zs] prefix, used for every API call and key interaction. */
export const log = (...args: unknown[]) => console.info("[zs]", ...args);
export const logError = (...args: unknown[]) => console.error("[zs]", ...args);
