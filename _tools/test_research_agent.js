#!/usr/bin/env node
'use strict';

const assert = require('assert');
const path = require('path');
const A = require(path.join(__dirname, '..', 'core', 'research_agent.js'));

(async function main() {
  const tasks = A.createDemoTasks(12);
  const scheduler = A.createScheduler({ handlers: A.createDemoHandlers(), maxConcurrent: 4 });
  const result = await scheduler.run(tasks);

  assert.strictEqual(result.ok, true, 'demo pipeline should succeed');
  assert.strictEqual(result.metrics.tasks, 60);
  assert.strictEqual(result.metrics.success, 60);
  assert.strictEqual(result.metrics.failed, 0);
  assert.ok(result.metrics.selfLoops >= 2, 'independent verification should trigger bounded self-loop');
  assert.ok(result.metrics.attempts > result.metrics.tasks, 'retries must be counted');

  const dataWorkers = result.metrics.workers.filter(w => w.role === 'data' && w.completed > 0);
  assert.ok(dataWorkers.length >= 2, 'least-loaded assignment should use both data workers');

  const badTasks = [
    { id: 'a', role: 'compute', deps: [], maxAttempts: 2, handler: async () => ({ ok: false, retryable: true, feedback: 'no' }) },
    { id: 'b', role: 'report', deps: ['a'], handler: async () => ({ ok: true }) }
  ];
  const badScheduler = A.createScheduler({
    workers: [{ id: 'one', role: '*', capacity: 1 }],
    maxConcurrent: 1,
    handlers: { compute: badTasks[0].handler, report: badTasks[1].handler }
  });
  const bad = await badScheduler.run(badTasks);
  assert.strictEqual(bad.ok, false);
  assert.strictEqual(bad.tasks.find(t => t.id === 'a').state, 'failed');
  assert.strictEqual(bad.tasks.find(t => t.id === 'b').state, 'skipped');

  const noWorker = await A.createScheduler({
    workers: [{ id: 'only-plan', role: 'planner', capacity: 1 }],
    maxConcurrent: 1,
    handlers: { compute: async () => ({ ok: true }) }
  }).run([{ id: 'x', role: 'compute', deps: [] }]);
  assert.strictEqual(noWorker.ok, false);
  assert.strictEqual(noWorker.tasks[0].state, 'failed');


  const cyclicRetry = await A.createScheduler({
    workers: [{ id: 'one', role: '*', capacity: 1 }], maxConcurrent: 1,
    handlers: {
      a: async () => ({ ok: false, retryable: true, retryTarget: 'b', feedback: 'a rejects' }),
      b: async () => ({ ok: false, retryable: true, retryTarget: 'a', feedback: 'b rejects' })
    }
  }).run([
    { id: 'a', role: 'a', maxAttempts: 2, retryTarget: 'b' },
    { id: 'b', role: 'b', maxAttempts: 2, retryTarget: 'a' }
  ]);
  assert.strictEqual(cyclicRetry.metrics.attempts, 4, 'cross-task retries must be cumulative and bounded');
  assert.strictEqual(cyclicRetry.ok, false);
  assert.ok(cyclicRetry.tasks.every(t => t.state === 'failed'));

  const globalBudget = await A.createScheduler({
    workers: [{ id: 'one', role: '*', capacity: 1 }], maxConcurrent: 1, maxTotalAttempts: 2,
    handler: async () => ({ ok: false, retryable: true, feedback: 'no' })
  }).run([
    { id: 'a', maxAttempts: 3 }, { id: 'b', maxAttempts: 3 }, { id: 'c', maxAttempts: 3 }
  ]);
  assert.strictEqual(globalBudget.metrics.attempts, 2, 'global attempt budget must stop all pending work');

  await assert.rejects(() => A.createScheduler().run([
    { id: 'dup' }, { id: 'dup' }
  ]), /重复/);
  await assert.rejects(() => A.createScheduler().run([
    { id: 'a', deps: ['b'] }, { id: 'b', deps: ['a'] }
  ]), /循环/);
  await assert.rejects(() => A.createScheduler().run([
    { id: 'a', deps: ['missing'] }
  ]), /不存在/);

  const timedOut = await A.createScheduler({
    workers: [{ id: 'one', role: '*', capacity: 1 }], maxConcurrent: 1, maxDurationMs: 20,
    handler: () => new Promise(() => {})
  }).run([{ id: 'hang', maxAttempts: 1 }]);
  assert.strictEqual(timedOut.tasks[0].state, 'failed');
  assert.match(timedOut.tasks[0].error, /timeout|deadline/);

  console.log('TEST cross_task_retry_bounded PASS');
  console.log('TEST dag_validation_and_timeout PASS');
  console.log('TEST demo_pipeline PASS');
  console.log('TEST bounded_retry_and_skip PASS');
  console.log('TEST no_eligible_worker PASS');
  console.log('VERDICT PASS');
})().catch(err => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
