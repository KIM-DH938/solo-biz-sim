// WebAudio API 기반 8-bit 레트로 칩튠 효과음(코인·레벨업·대화·위기 경보) 합성 모듈
window.BizAudio = (() => {
  let ctx = null;
  let muted = false;

  function ensureCtx() {
    if (muted) return null;
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
    }
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return ctx;
  }

  function tone(freq, dur, type = "square", vol = 0.06, delay = 0) {
    const c = ensureCtx();
    if (!c) return;
    const now = c.currentTime + delay;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    gain.gain.setValueAtTime(vol, now);
    gain.gain.exponentialRampToValueAtTime(0.0008, now + dur);
    osc.connect(gain);
    gain.connect(c.destination);
    osc.start(now);
    osc.stop(now + dur + 0.01);
  }

  return {
    isMuted: () => muted,
    toggleMute: () => {
      muted = !muted;
      if (!muted) tone(660, 0.06, "square", 0.05);
      return muted;
    },
    tap: () => tone(520, 0.045, "square", 0.045),
    blip: () => tone(420 + Math.random() * 90, 0.035, "square", 0.035),
    coin: () => {
      tone(988, 0.07, "square", 0.06, 0);
      tone(1318, 0.14, "square", 0.06, 0.065);
    },
    quest: () => {
      [523, 659, 784, 1046].forEach((f, i) => tone(f, 0.09, "square", 0.06, i * 0.07));
    },
    levelUp: () => {
      [523, 659, 784, 659, 1046, 1318].forEach((f, i) => tone(f, 0.11, "square", 0.065, i * 0.085));
    },
    alarm: () => {
      tone(310, 0.12, "sawtooth", 0.06, 0);
      tone(220, 0.16, "sawtooth", 0.06, 0.13);
    },
    battle: () => {
      [440, 392, 349, 293, 587].forEach((f, i) => tone(f, 0.08, "sawtooth", 0.055, i * 0.065));
    },
    bankrupt: () => {
      [330, 293, 261, 196].forEach((f, i) => tone(f, 0.22, "sawtooth", 0.06, i * 0.18));
    },
  };
})();
