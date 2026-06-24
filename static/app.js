"use strict";

const byId = (id) => document.getElementById(id);
const elements = {
  connection: byId("connection"), pm1: byId("pm1"), pm25: byId("pm25"), pm10: byId("pm10"),
  cf1Pm1: byId("cf1-pm1"), cf1Pm25: byId("cf1-pm25"),
  cf1Pm10: byId("cf1-pm10"), particles03: byId("particles-03"), particles05: byId("particles-05"),
  particles10: byId("particles-10"), particles25: byId("particles-25"), particles50: byId("particles-50"),
  particles100: byId("particles-100"), averages: byId("averages"), lastReading: byId("last-reading"),
  serialPort: byId("serial-port"), firmwareVersion: byId("firmware-version"),
  sensorStatus: byId("sensor-status"), frameCounts: byId("frame-counts"), chart: byId("chart"),
  averageWindow: byId("average-window")
};

const averageElements = {
  pm1_0: byId("avg-pm1"), pm2_5: byId("avg-pm25"), pm10: byId("avg-pm10"),
  pm1_0_cf1: byId("avg-cf1-pm1"), pm2_5_cf1: byId("avg-cf1-pm25"), pm10_cf1: byId("avg-cf1-pm10"),
  particles_0_3: byId("avg-particles-03"), particles_0_5: byId("avg-particles-05"),
  particles_1_0: byId("avg-particles-10"), particles_2_5: byId("avg-particles-25"),
  particles_5_0: byId("avg-particles-50"), particles_10_0: byId("avg-particles-100")
};

let readings = [];

function setConnection(kind, text) {
  elements.connection.className = `status ${kind}`;
  elements.connection.innerHTML = `<span></span>${text}`;
}

function timeLabel(timestamp) {
  if (!timestamp) return "—";
  return new Date(timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function displayValue(element, latest, field, formatted = false) {
  const value = latest ? latest[field] : null;
  element.textContent = value == null ? "—" : (formatted ? value.toLocaleString() : value);
}

function formatDuration(seconds) {
  return seconds < 120 ? "1 minute" : `${seconds / 60} minutes`;
}

function updateDashboard(data) {
  setConnection(data.connected ? "online" : "offline", data.connected ? "Sensor online" : "Sensor offline");
  const latest = data.latest;
  elements.pm1.textContent = latest ? latest.pm1_0 : "—";
  elements.pm25.textContent = latest ? latest.pm2_5 : "—";
  elements.pm10.textContent = latest ? latest.pm10 : "—";
  displayValue(elements.cf1Pm1, latest, "pm1_0_cf1");
  displayValue(elements.cf1Pm25, latest, "pm2_5_cf1");
  displayValue(elements.cf1Pm10, latest, "pm10_cf1");
  displayValue(elements.particles03, latest, "particles_0_3", true);
  displayValue(elements.particles05, latest, "particles_0_5", true);
  displayValue(elements.particles10, latest, "particles_1_0", true);
  displayValue(elements.particles25, latest, "particles_2_5", true);
  displayValue(elements.particles50, latest, "particles_5_0", true);
  displayValue(elements.particles100, latest, "particles_10_0", true);
  const avg = data.averages;
  Object.entries(averageElements).forEach(([field, element]) => {
    const value = avg[field];
    element.textContent = value == null ? "— average" : `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })} average`;
  });
  elements.averages.textContent = `${formatDuration(data.average_window_seconds)} · ${data.average_sample_count.toLocaleString()} readings`;
  elements.lastReading.textContent = latest ? timeLabel(latest.timestamp) : "Waiting for data";
  elements.serialPort.textContent = data.serial_port || data.last_error || "Searching…";
  if (latest) {
    const firmware = latest.sensor_firmware;
    elements.firmwareVersion.textContent = `0x${firmware.toString(16).padStart(2, "0").toUpperCase()} (${firmware})`;
    elements.sensorStatus.textContent = latest.sensor_error === 0 ? "0 · OK" : `${latest.sensor_error} · Sensor reports an error`;
  } else {
    elements.firmwareVersion.textContent = "—";
    elements.sensorStatus.textContent = "—";
  }
  elements.frameCounts.textContent = `${data.frames_received.toLocaleString()} / ${data.bad_checksums.toLocaleString()}`;
  readings = data.readings || [];
  drawChart();
}

async function refresh() {
  try {
    const seconds = elements.averageWindow.value;
    const response = await fetch(`/api/status?limit=300&average_seconds=${seconds}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`Server returned ${response.status}`);
    updateDashboard(await response.json());
  } catch (error) {
    setConnection("offline", "Dashboard unavailable");
    elements.serialPort.textContent = error.message;
  }
}

elements.averageWindow.addEventListener("change", refresh);

function drawChart() {
  const canvas = elements.chart;
  const rect = canvas.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, Math.round(rect.width * ratio));
  canvas.height = Math.max(1, Math.round(rect.height * ratio));
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const width = rect.width;
  const height = rect.height;
  const pad = { left: 38, right: 8, top: 12, bottom: 25 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const css = getComputedStyle(document.documentElement);
  const lineColor = css.getPropertyValue("--line").trim();
  const muted = css.getPropertyValue("--muted").trim();
  const series = [
    ["pm1_0", css.getPropertyValue("--mint").trim()],
    ["pm2_5", css.getPropertyValue("--gold").trim()],
    ["pm10", css.getPropertyValue("--coral").trim()]
  ];
  ctx.clearRect(0, 0, width, height);
  const maxValue = Math.max(10, ...readings.flatMap((item) => series.map(([key]) => item[key] || 0)));
  const yMax = Math.ceil(maxValue / 10) * 10;
  ctx.font = "11px system-ui";
  ctx.fillStyle = muted;
  ctx.strokeStyle = lineColor;
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i += 1) {
    const y = pad.top + (plotH * i / 4);
    ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(width - pad.right, y); ctx.stroke();
    const label = Math.round(yMax * (1 - i / 4));
    ctx.fillText(String(label), 4, y + 4);
  }
  if (readings.length < 2) {
    ctx.fillText("Waiting for readings…", pad.left + 12, pad.top + plotH / 2);
    return;
  }
  series.forEach(([key, color]) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    readings.forEach((item, index) => {
      const x = pad.left + plotW * index / (readings.length - 1);
      const y = pad.top + plotH * (1 - item[key] / yMax);
      if (index === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  });
  ctx.fillStyle = muted;
  ctx.fillText(timeLabel(readings[0].timestamp), pad.left, height - 5);
  const end = timeLabel(readings[readings.length - 1].timestamp);
  ctx.fillText(end, width - pad.right - ctx.measureText(end).width, height - 5);
}

window.addEventListener("resize", drawChart);
refresh();
setInterval(refresh, 2000);
