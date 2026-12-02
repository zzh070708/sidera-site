#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const A = require(path.join(__dirname, '..', 'core', 'research_agent.js'));

const TASK_COUNT = 24;
const REPS = 5;
const OUT_DIR = path.resolve(__dirname, '..', '..', '01_留痕', '环节5_结果验证');
const VERSION = '20261128e';
const JSON_OUT = path.join(OUT_DIR, '20261128_多智能体调度基准_v' + VERSION + '.json');
const TXT_OUT = path.join(OUT_DIR, '20261128_多智能体调度基准_v' + VERSION + '.txt');
const SCENARIOS = [
  { name: 'single_serial', label: '单智能体串行', options: { workers: [{ id: 'single-agent', role: '*', capacity: 1 }], maxConcurrent: 1 } },
  { name: 'multi_c1', label: '多智能体并发1', options: { maxConcurrent: 1 } },
  { name: 'multi_c2', label: '多智能体并发2', options: { maxConcurrent: 2 } },
  { name: 'multi_c4', label: '多智能体并发4', options: { maxConcurrent: 4 } }
];

function median(values) {
  const a = values.slice().sort((x, y) => x - y);
  const n = a.length;
  return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2;
}

function summarize(runs) {
  return {
    makespanMs: median(runs.map(r => r.metrics.makespanMs)),
    throughputPerSec: median(runs.map(r => r.metrics.throughputPerSec)),
    avgLatencyMs: median(runs.map(r => r.metrics.avgLatencyMs)),
    successRate: median(runs.map(r => r.metrics.successRate)),
    selfLoops: median(runs.map(r => r.metrics.selfLoops)),
    attempts: median(runs.map(r => r.metrics.attempts))
  };
}

async function runScenario(scenario) {
  const tasks = A.createDemoTasks(TASK_COUNT);
  const scheduler = A.createScheduler(Object.assign({ handlers: A.createDemoHandlers() }, scenario.options));
  return scheduler.run(tasks);
}

(async function main() {
  if (process.argv.includes('--force')) {
    throw new Error('本脚本禁止覆盖既有证据；如需另跑，请修改 VERSION 后执行');
  }
  if (fs.existsSync(JSON_OUT) || fs.existsSync(TXT_OUT)) {
    throw new Error('输出文件已存在，拒绝覆盖：' + JSON_OUT + ' / ' + TXT_OUT);
  }
  const runs = {};
  SCENARIOS.forEach(s => { runs[s.name] = []; });
  let lastC4 = null;
  for (let i = 0; i < REPS; i++) {
    const order = i % 2 === 0 ? SCENARIOS : SCENARIOS.slice().reverse();
    for (const scenario of order) {
      const result = await runScenario(scenario);
      runs[scenario.name].push(result);
      if (scenario.name === 'multi_c4') lastC4 = result;
    }
  }

  const summary = {};
  SCENARIOS.forEach(s => { summary[s.name] = summarize(runs[s.name]); });
  const speedup = summary.single_serial.makespanMs / summary.multi_c4.makespanMs;
  const throughputGain = summary.multi_c4.throughputPerSec / summary.single_serial.throughputPerSec;
  const traceCounts = {};
  (lastC4.trace || []).forEach(e => { traceCounts[e.type] = (traceCounts[e.type] || 0) + 1; });

  const report = {
    schema: 3,
    generatedAt: new Date().toISOString(),
    version: VERSION,
    evidenceKind: 'deterministic_synthetic_demo',
    evidenceSource: 'createDemoHandlers_setTimeout_not_observation',
    module: '3_站点源码_v20261115e/core/research_agent.js',
    taskCount: TASK_COUNT,
    repetitions: REPS,
    controlledVariables: 'same tasks, same handlers, same retry policy; only worker organization and concurrency change',
    interpretation: '仅验证调度器有界执行与并发组织，不是天文观测精度或真实科研实验。',
    scenarios: SCENARIOS.map(s => ({ name: s.name, label: s.label, options: s.options, median: summary[s.name] })),
    speedupSingleSerialToC4: speedup,
    throughputGainSingleSerialToC4: throughputGain,
    traceCounts,
    raw: Object.fromEntries(Object.entries(runs).map(([k, v]) => [k, v.map(r => r.metrics)])),
    lastC4Trace: lastC4.trace,
    verdict: speedup > 1 ? 'PASS' : 'FAIL'
  };

  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(JSON_OUT, JSON.stringify(report, null, 2) + '\n', 'utf8');
  const lines = [
    '# 多智能体调度基准 :: ' + VERSION,
    '',
    'TASK_COUNT ' + TASK_COUNT,
    'REPETITIONS ' + REPS,
    'CONTROL same tasks / same handlers / same retry policy',
    'EVIDENCE_KIND deterministic_synthetic_demo',
    'EVIDENCE_SOURCE createDemoHandlers_setTimeout_not_observation',
    ''
  ];
  SCENARIOS.forEach(s => {
    const m = summary[s.name];
    lines.push(
      s.name.toUpperCase() + '_MAKESPAN_MS ' + m.makespanMs.toFixed(3),
      s.name.toUpperCase() + '_THROUGHPUT_PER_SEC ' + m.throughputPerSec.toFixed(3),
      s.name.toUpperCase() + '_SUCCESS_RATE ' + m.successRate.toFixed(3),
      s.name.toUpperCase() + '_SELF_LOOPS ' + m.selfLoops,
      s.name.toUpperCase() + '_ATTEMPTS ' + m.attempts,
      ''
    );
  });
  lines.push(
    'SPEEDUP_SINGLE_SERIAL_TO_C4 ' + speedup.toFixed(3),
    'THROUGHPUT_GAIN_SINGLE_SERIAL_TO_C4 ' + throughputGain.toFixed(3),
    'TRACE_COUNTS ' + JSON.stringify(traceCounts),
    '',
    'NOTE 耗时来自本机真实 setTimeout 执行，非估算；handler 是确定性合成演示，不是真实观测。',
    'NOTE 这是调度器压力基准，不是天文观测精度实验；不得把成功率写成真实科研任务成功率。',
    'VERDICT ' + report.verdict
  );
  fs.writeFileSync(TXT_OUT, lines.join('\n') + '\n', 'utf8');
  console.log(lines.join('\n'));
  console.log('WROTE', JSON_OUT);
  console.log('WROTE', TXT_OUT);
})().catch(err => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
