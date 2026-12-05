"use client";

import { useEffect, useState } from "react";
import { log, logError } from "@/lib/log";
import { getDucker } from "./bus";

/**
 * Narration channel: one shared <audio> for read-aloud clips. While a clip plays the background
 * player is ducked (volume lowered, or paused for Spotify, whose embed has no volume control)
 * and restored when the clip ends, errors or is stopped.
 */
let el: HTMLAudioElement | null = null;
let current: string | null = null;
const subs = new Set<(url: string | null) => void>();
const emit = () => subs.forEach((f) => f(current));

function end() {
  if (current === null) return;
  current = null;
  getDucker()?.restore();
  emit();
}

function stop() {
  if (el) {
    el.pause();
    el.removeAttribute("src");
    el.load();
  }
  end();
}

async function speak(url: string): Promise<void> {
  if (typeof window === "undefined") return;
  if (!el) {
    el = new Audio();
    el.preload = "auto";
    el.addEventListener("ended", end);
    el.addEventListener("error", () => {
      if (current) logError("audio: narration failed", current);
      end();
    });
  }
  if (current) stop();
  current = url;
  log("audio: narration start", url);
  getDucker()?.duck();
  emit();
  el.src = url;
  try {
    await el.play();
  } catch (e) {
    logError("audio: narration play rejected", e);
    end();
  }
}

export function useAudio() {
  const [playing, setPlaying] = useState<string | null>(current);
  useEffect(() => {
    subs.add(setPlaying);
    return () => {
      subs.delete(setPlaying);
    };
  }, []);
  return {
    /** Play a clip, ducking the background music; resolves when playback has started. */
    speak: speak,
    stop: stop,
    /** URL of the clip currently playing, or null. */
    playing,
  };
}
