/** Turn a pasted link into a playable source. Pure, no DOM. */
export type AudioSource =
  | { kind: "spotify"; embed: string; label: string }
  | { kind: "youtube"; video?: string; list?: string; label: string }
  | { kind: "audio"; url: string; label: string };

export const PRESETS: { name: string; url: string }[] = [
  { name: "Spotify: Lofi Beats", url: "https://open.spotify.com/playlist/37i9dQZF1DWWQRwui0ExPn" },
  { name: "YouTube: Lofi Girl study", url: "https://www.youtube.com/watch?v=lTRiuFIWV54" },
  { name: "Spotify: Peaceful Piano", url: "https://open.spotify.com/playlist/37i9dQZF1DX4sWSpwq3LiO" },
];

export function parseSource(input: string): AudioSource | null {
  const raw = input.trim();
  if (!raw) return null;
  const spUri = raw.match(/^spotify:(playlist|album|track|episode|show|artist):([A-Za-z0-9]+)$/);
  if (spUri) return { kind: "spotify", embed: `${spUri[1]}/${spUri[2]}`, label: `Spotify ${spUri[1]}` };
  let u: URL;
  try {
    u = new URL(raw);
  } catch {
    return null;
  }
  if (!/^https?:$/.test(u.protocol)) return null;
  const host = u.hostname.replace(/^www\./, "");
  if (host === "open.spotify.com") {
    const m = u.pathname.match(/^\/(?:intl-[a-z]+\/)?(?:embed\/)?(playlist|album|track|episode|show|artist)\/([A-Za-z0-9]+)/);
    return m ? { kind: "spotify", embed: `${m[1]}/${m[2]}`, label: `Spotify ${m[1]}` } : null;
  }
  if (["youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"].includes(host)) {
    const list = u.searchParams.get("list") ?? undefined;
    let video = u.searchParams.get("v") ?? undefined;
    if (host === "youtu.be") video = u.pathname.slice(1) || undefined;
    const em = u.pathname.match(/^\/(?:embed|shorts|live)\/([\w-]{6,})/);
    if (em) video = em[1];
    if (!video && !list) return null;
    return { kind: "youtube", video, list, label: list ? "YouTube playlist" : "YouTube video" };
  }
  return { kind: "audio", url: u.toString(), label: decodeURIComponent(u.pathname.split("/").pop() || host) };
}
