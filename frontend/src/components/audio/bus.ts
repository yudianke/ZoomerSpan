/** Tiny module-level bus: lets narration (useAudio) duck whatever background player is mounted. */
export interface Ducker {
  duck(): void;
  restore(): void;
}
let ducker: Ducker | null = null;
export const registerDucker = (d: Ducker | null) => {
  ducker = d;
};
export const getDucker = () => ducker;
