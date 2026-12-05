/** Lazy SDK loaders: nothing is fetched until a source of that kind is chosen. */
import { log, logError } from "@/lib/log";

/* eslint-disable @typescript-eslint/no-explicit-any */
let ytP: Promise<any> | null = null;
let spP: Promise<any> | null = null;

function script(src: string) {
  const s = document.createElement("script");
  s.src = src;
  s.async = true;
  document.head.appendChild(s);
  return s;
}

export function loadYouTube(): Promise<any> {
  const w = window as any;
  if (w.YT?.Player) return Promise.resolve(w.YT);
  ytP ??= new Promise((resolve, reject) => {
    log("audio: loading YouTube IFrame API");
    const prev = w.onYouTubeIframeAPIReady;
    w.onYouTubeIframeAPIReady = () => {
      prev?.();
      resolve(w.YT);
    };
    script("https://www.youtube.com/iframe_api").onerror = () => {
      ytP = null;
      logError("audio: YouTube API failed to load");
      reject(new Error("YouTube API failed to load"));
    };
  });
  return ytP;
}

export function loadSpotify(): Promise<any> {
  const w = window as any;
  spP ??= new Promise((resolve, reject) => {
    log("audio: loading Spotify iFrame API");
    w.onSpotifyIframeApiReady = (api: any) => resolve(api);
    script("https://open.spotify.com/embed/iframe-api/v1").onerror = () => {
      spP = null;
      logError("audio: Spotify API failed to load");
      reject(new Error("Spotify API failed to load"));
    };
  });
  return spP;
}
