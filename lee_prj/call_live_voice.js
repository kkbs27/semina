const sessions = new WeakMap();
const language = { langs: ["ko-KR"], processLocally: true };
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;

function pitch(samples, rate) {
  const step = Math.max(1, Math.floor(rate / 8000));
  const reduced = rate / step;
  let best = 0;
  let period = 0;
  let before = 0;
  let last = 0;
  for (let delay = Math.floor(reduced / 420); delay <= Math.floor(reduced / 75); delay++) {
    let product = 0;
    let energyA = 0;
    let energyB = 0;
    for (let i = 0; i + delay * step < samples.length; i += step) {
      const a = samples[i];
      const b = samples[i + delay * step];
      product += a * b;
      energyA += a * a;
      energyB += b * b;
    }
    const score = product / Math.sqrt(energyA * energyB || 1);
    if (last > before && last >= score && last > best + 0.05) {
      period = delay - 1;
      best = last;
    }
    before = last;
    last = score;
  }
  return best >= 0.72 && period ? reduced / period : 0;
}

function supported() {
  return Boolean(Speech?.available && "processLocally" in Speech.prototype);
}

export default function ({ parentElement, setTriggerValue, data }) {
  const $ = id => parentElement.querySelector("#" + id);
  let session = sessions.get(parentElement);
  if (!session) {
    session = { waiting: [], packet: null, generation: 0 };
    sessions.set(parentElement, session);
  }
  session.send = setTriggerValue;
  if (session.packet === data?.ack) session.packet = null;

  function sendNext() {
    if (session.packet || !session.waiting.length) return;
    const packet = session.waiting.shift();
    session.packet = packet.id;
    session.send("turn", packet);
  }

  function queue(text) {
    const cleaned = text.trim();
    if (!cleaned) return;
    if (session.waiting.length >= 12) {
      const review = $("review");
      review.value = [review.value, cleaned].filter(Boolean).join(" ").slice(0,3000);
      $("status").textContent = "AI 대기열이 찼습니다. 추가 전사는 확인 후 등록하세요.";
      return;
    }
    session.waiting.push({
      id: crypto.randomUUID(), text: cleaned.slice(0,3000), signal: $("signal").textContent,
    });
    sendNext();
  }

  function stop() {
    session.generation++;
    session.recognition?.abort();
    session.recognition = null;
    session.stream?.getTracks().forEach(track => track.stop());
    session.stream = null;
    clearInterval(session.timer);
    session.audio?.close().catch(() => {});
    session.audio = null;
    $("start").disabled = false;
  }

  function meter(stream, generation) {
    if (!window.AudioContext) return;
    const context = new AudioContext();
    session.audio = context;
    const analyzer = context.createAnalyser();
    analyzer.fftSize = 2048;
    context.createMediaStreamSource(new MediaStream(stream.getAudioTracks())).connect(analyzer);
    void context.resume().catch(() => {});
    const samples = new Float32Array(analyzer.fftSize);
    const levels = [];
    const pitches = [];
    session.timer = setInterval(() => {
      if (session.generation !== generation) return;
      analyzer.getFloatTimeDomainData(samples);
      const rms = Math.sqrt(samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length);
      levels.push(Math.round(20 * Math.log10(Math.max(rms, 0.00001))));
      pitches.push(rms > 0.012 ? pitch(samples, context.sampleRate) : 0);
      if (levels.length > 25) { levels.shift(); pitches.shift(); }
      const sorted = [...levels].sort((a, b) => a - b);
      const quiet = sorted[Math.floor(sorted.length * 0.2)];
      const voiced = pitches.filter(Boolean);
      const variation = voiced.length >= 8
        ? Math.round(12 * Math.log2(Math.max(...voiced) / Math.min(...voiced))) + "반음 범위"
        : "유성음 부족";
      $("signal").textContent = `낮은 음량 구간 ${quiet} dBFS · 피치 변화 ${variation}${quiet > -39 ? " · 배경음·겹침 확인" : ""}`;
    }, 180);
  }

  $("start").onclick = async () => {
    if ($("start").disabled) return;
    $("start").disabled = true;
    const generation = ++session.generation;
    $("signal").textContent = "";
    $("status").textContent = "입력 권한과 한국어 기기 내 음성 인식 확인 중";
    try {
      const stream = $("source").value === "tab"
        ? await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })
        : await navigator.mediaDevices.getUserMedia({ audio: { noiseSuppression: false, autoGainControl: false } });
      if (session.generation !== generation) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      session.stream = stream;
      const track = stream.getAudioTracks()[0];
      if (!track) throw new Error("탭 공유에서 오디오를 포함해 주세요.");
      track.addEventListener("ended", () => {
        if (generation !== session.generation) return;
        stop();
        $("status").textContent = "공유 음성 입력이 종료되었습니다.";
      }, { once: true });
      meter(stream, generation);
      const availability = supported() ? await Speech.available(language).catch(() => "unavailable") : "unavailable";
      if (generation !== session.generation) return;
      if (availability !== "available") {
        $("status").textContent = "음성 신호 측정 중. 한국어 음성팩을 설치하거나 발화를 직접 입력하세요.";
        return;
      }
      const recognition = new Speech();
      session.recognition = recognition;
      recognition.lang = "ko-KR";
      recognition.processLocally = true;
      recognition.interimResults = true;
      recognition.continuous = true;
      let restart = true;
      recognition.onstart = () => { $("status").textContent = "한국어 기기 내 전사 중"; };
      recognition.onresult = event => {
        if (generation !== session.generation) return;
        const pending = [];
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const result = event.results[i];
          const text = result[0].transcript.trim();
          if (!result.isFinal) pending.push(text);
          else if ($("auto").checked) queue(text);
          else $("review").value = [$("review").value, text].filter(Boolean).join(" ").slice(0,3000);
        }
        $("status").textContent = pending.length ? "전사 중 · " + pending.join(" ") : "확정 발화 감지";
      };
      recognition.onerror = event => {
        if (generation !== session.generation || event.error === "no-speech") return;
        restart = false;
        $("status").textContent = "전사가 중단되었습니다. 음성 신호는 계속 측정합니다.";
      };
      recognition.onend = () => {
        if (generation !== session.generation || !restart) return;
        try { recognition.start(track); }
        catch { $("status").textContent = "전사가 종료되었습니다. 발화를 직접 입력할 수 있습니다."; }
      };
      try { recognition.start(track); }
      catch { $("status").textContent = "선택한 음성을 전사할 수 없습니다. 음성 신호는 계속 측정합니다."; }
    } catch (error) {
      if (generation !== session.generation) return;
      stop();
      $("status").textContent = "입력을 시작할 수 없습니다. 마이크 권한과 입력 장치를 확인하세요.";
    }
  };
  $("stop").onclick = () => {
    stop();
    $("status").textContent = "청취가 중지되었습니다.";
  };
  $("submit").onclick = () => {
    const review = $("review");
    const text = review.value;
    review.value = "";
    queue(text);
  };
  $("install").onclick = async () => {
    if (!supported() || !Speech.install) {
      $("status").textContent = "이 브라우저는 기기 내 음성팩 설치를 지원하지 않습니다.";
      return;
    }
    $("install").disabled = true;
    try {
      const ready = await Speech.install({ langs: ["ko-KR"] });
      $("status").textContent = ready ? "한국어 음성팩 설치 완료. 다시 청취를 시작하세요." : "한국어 음성팩을 설치할 수 없습니다.";
    } catch {
      $("status").textContent = "한국어 음성팩 설치가 제한된 환경입니다.";
    } finally {
      $("install").disabled = false;
    }
  };

  const host = parentElement.host || parentElement;
  const observer = new MutationObserver(() => {
    if (host.isConnected) return;
    stop();
    observer.disconnect();
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
  queueMicrotask(sendNext);
  return () => {
    observer.disconnect();
    if (!host.isConnected) stop();
  };
}
