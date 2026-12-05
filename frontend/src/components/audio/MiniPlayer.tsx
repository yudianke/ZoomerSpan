"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { log, logError } from "@/lib/log";
import { registerDucker } from "./bus";
import { loadSpotify, loadYouTube } from "./loaders";
import { PRESETS, parseSource, type AudioSource } from "./source";

/* eslint-disable @typescript-eslint/no-explicit-any */
const KEY = "zs-audio";
const DUCK = 0.2;

interface Engine {
  play(): void;
  pause(): void;
  setVolume?(v: number): void;
  destroy(): void;
}

/**
 * Floating background-audio player: a small capsule that expands into a panel.
 * Sources: Spotify link, YouTube video/playlist, or a direct audio URL. Mount once in a layout
 * (it keeps playing while collapsed). Narration via useAudio() ducks it automatically.
 */
export default function MiniPlayer({ className = "" }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [src, setSrc] = useState<AudioSource | null>(null);
  const [playing, setPlaying] = useState(false);
  const [ready, setReady] = useState(false);
  const [volume, setVolume] = useState(0.7);
  const [error, setError] = useState("");
  const host = useRef<HTMLDivElement>(null);
  const engine = useRef<Engine | null>(null);
  const volRef = useRef(0.7);
  const wasPlaying = useRef(false);
  const playingRef = useRef(false);
  useEffect(() => {
    playingRef.current = playing;
  }, [playing]);

  // restore last session (after hydration, so SSR markup matches)
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) ?? "{}");
      if (typeof s.open === "boolean") setOpen(s.open);
      if (typeof s.volume === "number") {
        setVolume(s.volume);
        volRef.current = s.volume;
      }
      if (typeof s.url === "string") {
        setInput(s.url);
        setSrc(parseSource(s.url));
      }
    } catch {}
  }, []);
  /* eslint-enable react-hooks/set-state-in-effect */

  const save = useCallback((patch: Record<string, unknown>) => {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) ?? "{}");
      localStorage.setItem(KEY, JSON.stringify({ ...s, ...patch }));
    } catch {}
  }, []);

  // (re)build the engine whenever the source changes
  useEffect(() => {
    const h = host.current;
    if (!src || !h) return;
    let dead = false;
    setReady(false);
    setPlaying(false);
    setError("");
    const mount = document.createElement("div");
    h.replaceChildren(mount);
    const fail = (e: unknown) => {
      logError("audio: source failed", src.kind, e);
      if (!dead) setError("Could not load this source.");
    };
    log("audio: load", src.kind, src.label);

    if (src.kind === "audio") {
      const a = new Audio(src.url);
      a.loop = true;
      a.volume = volRef.current;
      a.onplay = () => setPlaying(true);
      a.onpause = () => setPlaying(false);
      a.onerror = () => fail(a.error);
      a.oncanplay = () => !dead && setReady(true);
      engine.current = {
        play: () => void a.play().catch(fail),
        pause: () => a.pause(),
        setVolume: (v) => (a.volume = v),
        destroy: () => {
          a.pause();
          a.removeAttribute("src");
          a.load();
        },
      };
    } else if (src.kind === "youtube") {
      mount.className = "aspect-video w-full overflow-hidden rounded-lg";
      loadYouTube()
        .then((YT) => {
          if (dead) return;
          const p = new YT.Player(mount, {
            width: "100%",
            height: "100%",
            playerVars: { playsinline: 1, rel: 0, ...(src.list ? { listType: "playlist", list: src.list } : {}) },
            videoId: src.video,
            events: {
              onReady: () => {
                p.setVolume(Math.round(volRef.current * 100));
                setReady(true);
              },
              onStateChange: (e: any) => setPlaying(e.data === 1 || e.data === 3),
              onError: fail,
            },
          });
          engine.current = {
            play: () => p.playVideo(),
            pause: () => p.pauseVideo(),
            setVolume: (v) => p.setVolume(Math.round(v * 100)),
            destroy: () => p.destroy?.(),
          };
        })
        .catch(fail);
    } else {
      loadSpotify()
        .then((api) => {
          if (dead) return;
          api.createController(mount, { uri: `spotify:${src.embed.replace("/", ":")}`, width: "100%", height: 152 }, (c: any) => {
            if (dead) return c.destroy?.();
            c.addListener("ready", () => setReady(true));
            c.addListener("playback_update", (e: any) => setPlaying(!e.data.isPaused));
            setReady(true);
            engine.current = {
              play: () => c.resume(),
              pause: () => c.pause(),
              destroy: () => c.destroy?.(),
            };
          });
        })
        .catch(fail);
    }
    return () => {
      dead = true;
      engine.current?.destroy();
      engine.current = null;
      h.replaceChildren();
    };
  }, [src]);

  // narration ducking
  useEffect(() => {
    registerDucker({
      duck() {
        wasPlaying.current = playingRef.current;
        const e = engine.current;
        if (!e) return;
        if (e.setVolume) e.setVolume(volRef.current * DUCK);
        else e.pause(); // Spotify embeds have no volume control
        log("audio: ducked background", wasPlaying.current);
      },
      restore() {
        const e = engine.current;
        if (!e) return;
        if (e.setVolume) e.setVolume(volRef.current);
        else if (wasPlaying.current) e.play();
        log("audio: restored background");
      },
    });
    return () => registerDucker(null);
  }, []);

  const apply = (value: string) => {
    const s = parseSource(value);
    if (!s) return setError("Paste a Spotify, YouTube or direct audio link.");
    setInput(value);
    setSrc(s);
    save({ url: value });
  };
  const toggle = () => (playing ? engine.current?.pause() : engine.current?.play());
  const toggleOpen = () => {
    setOpen(!open);
    save({ open: !open });
  };

  const btn = "rounded-full px-3 py-1.5 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand";

  return (
    <aside
      aria-label="Background audio"
      className={`fixed bottom-3 left-3 z-30 max-w-[calc(100vw-1.5rem)] max-sm:bottom-16 ${className}`}
    >
      <div
        className={`mb-2 w-80 max-w-full rounded-2xl border border-line bg-white p-3 shadow-xl motion-safe:transition-opacity ${open ? "" : "hidden"}`}
        id="zs-audio-panel"
      >
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-bold text-navy">Study audio</h2>
          <button onClick={toggleOpen} className={`${btn} text-muted hover:bg-soft`} aria-label="Collapse audio panel">
            Hide
          </button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            apply(input);
          }}
          className="flex gap-2"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Spotify, YouTube or mp3 link"
            aria-label="Audio link"
            className="min-w-0 flex-1 rounded-lg border border-line px-2 py-1.5 text-sm"
          />
          <button type="submit" className={`${btn} bg-brand text-white hover:bg-brand-dark`}>
            Load
          </button>
        </form>
        {error && (
          <p role="alert" className="mt-1 text-xs text-red-600">
            {error}
          </p>
        )}
        <div className="mt-2 flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button key={p.url} onClick={() => apply(p.url)} className="rounded-full border border-line px-2 py-1 text-xs text-navy hover:bg-sky focus-visible:outline-2 focus-visible:outline-brand">
              {p.name}
            </button>
          ))}
        </div>
        <div ref={host} className="mt-2 empty:hidden" />
        {src && (
          <div className="mt-2 flex items-center gap-2">
            <button onClick={toggle} disabled={!ready} aria-pressed={playing} className={`${btn} bg-navy text-white disabled:opacity-50`}>
              {playing ? "Pause" : "Play"}
            </button>
            {src.kind !== "spotify" && (
              <label className="flex flex-1 items-center gap-2 text-xs text-muted">
                Vol
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={volume}
                  aria-label="Volume"
                  className="flex-1"
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    setVolume(v);
                    volRef.current = v;
                    engine.current?.setVolume?.(v);
                    save({ volume: v });
                  }}
                />
              </label>
            )}
          </div>
        )}
        {src?.kind === "spotify" && <p className="mt-1 text-[11px] text-muted">Signed-out Spotify plays 30-second previews; sign in inside the player for full tracks.</p>}
      </div>
      <div className="flex items-center gap-1.5">
        <button
          onClick={toggleOpen}
          aria-expanded={open}
          aria-controls="zs-audio-panel"
          aria-label={open ? "Collapse audio panel" : "Open study audio"}
          className="flex items-center gap-2 rounded-full border border-line bg-white/95 px-3 py-2 text-sm font-semibold text-navy opacity-90 shadow-lg backdrop-blur max-sm:size-10 max-sm:justify-center max-sm:px-0 hover:bg-sky focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
        >
          <span aria-hidden className={playing ? "motion-safe:animate-pulse" : ""}>
            {playing ? "♪" : "♫"}
          </span>
          <span className="max-w-32 truncate max-sm:sr-only">{src ? src.label : "Study audio"}</span>
        </button>
        {!open && src && ready && (
          <button
            onClick={toggle}
            aria-label={playing ? "Pause background audio" : "Play background audio"}
            className="rounded-full border border-line bg-white/95 px-3 py-2 text-sm font-semibold text-navy shadow-lg hover:bg-sky focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {playing ? "Pause" : "Play"}
          </button>
        )}
      </div>
    </aside>
  );
}
