/* ── core/research_agent.js ──────────────────────────────────────────────
   科研多智能体调度内核：DAG 依赖、动态优先级、最少负载（least-loaded）分配、独立复核、
   有界自循环与全程 trace。零依赖；浏览器暴露 window.AV_AGENT，Node 可 require。
   ──────────────────────────────────────────────────────────────────────── */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AV_AGENT = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function fail(message) { throw new Error(message); }

  function clockNow() {
    return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
  }

  function defaultSleep(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  function defaultWorkers() {
    return [
      { id: 'planner-1', role: 'planner', capacity: 1 },
      { id: 'data-1', role: 'data', capacity: 2 },
      { id: 'data-2', role: 'data', capacity: 2 },
      { id: 'compute-1', role: 'compute', capacity: 2 },
      { id: 'compute-2', role: 'compute', capacity: 2 },
      { id: 'verify-1', role: 'verify', capacity: 1 },
      { id: 'verify-2', role: 'verify', capacity: 1 },
      { id: 'report-1', role: 'report', capacity: 1 }
    ];
  }

  function createScheduler(options) {
    var o = options || {};
    var now = typeof o.now === 'function' ? o.now : clockNow;
    var sleep = typeof o.sleep === 'function' ? o.sleep : defaultSleep;
    var agingMs = typeof o.agingMs === 'number' && o.agingMs > 0 ? o.agingMs : 250;
    var maxConcurrent = typeof o.maxConcurrent === 'number' && o.maxConcurrent > 0 ? Math.floor(o.maxConcurrent) : 4;
    var maxDurationMs = typeof o.maxDurationMs === 'number' && o.maxDurationMs > 0 ? o.maxDurationMs : 30000;
    var workers = (o.workers || defaultWorkers()).map(function (w) {
      return {
        id: String(w.id), role: w.role || '*',
        capacity: Math.max(1, Number(w.capacity) || 1),
        load: 0, busyMs: 0, completed: 0
      };
    });
    var handlers = o.handlers || {};
    var fallbackHandler = typeof o.handler === 'function' ? o.handler : null;
    var trace = [];
    var selfLoops = 0;

    function emit(type, data) {
      trace.push({ t: now(), type: type, data: data || {} });
    }

    function roleMatches(worker, task) {
      return worker.role === '*' || worker.role === task.role;
    }

    function pickWorker(task) {
      var candidates = workers.filter(function (w) {
        return roleMatches(w, task) && w.load < w.capacity;
      });
      candidates.sort(function (a, b) {
        if (a.load !== b.load) return a.load - b.load;
        return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
      });
      return candidates[0] || null;
    }

    function priorityOf(task) {
      var age = Math.max(0, now() - (task.readyAt || now()));
      return (Number(task.priority) || 0) + age / agingMs;
    }

    function getHandler(task) {
      if (typeof task.handler === 'function') return task.handler;
      if (typeof handlers[task.role] === 'function') return handlers[task.role];
      if (fallbackHandler) return fallbackHandler;
      throw new Error('no handler for role ' + task.role);
    }

    async function executeTask(task, worker, budget, deadlineAt) {
      var started = now();
      var firstStart = started;
      var attempt = Number(task.attempts) || 0;
      var feedback = task.feedback || null;
      worker.load += 1;
      emit('task_start', { id: task.id, role: task.role, worker: worker.id });
      try {
        while (attempt < task.maxAttempts) {
          if (budget.used >= budget.limit || now() >= deadlineAt) {
            var stopError = budget.used >= budget.limit ? 'global attempt budget exhausted' : 'scheduler deadline exceeded';
            emit('task_failed', { id: task.id, attempt: attempt, worker: worker.id, error: stopError });
            return { status: 'failed', error: stopError, started: firstStart, ended: now() };
          }
          attempt += 1;
          task.attempts = attempt;
          budget.used += 1;
          emit('attempt_start', { id: task.id, attempt: attempt, worker: worker.id });
          try {
            var handler = getHandler(task);
            var work = handler(task, {
              attempt: attempt, feedback: feedback, worker: worker,
              sleep: sleep, now: now
            });
            var timer;
            var result = await Promise.race([work, new Promise(function (resolve, reject) {
              timer = setTimeout(function () { reject(new Error('task handler timeout')); }, Math.max(1, deadlineAt - now()));
            })]);
            clearTimeout(timer);
            if (result && result.ok === false) {
              if (result.retryable && task.retryTarget && attempt < task.maxAttempts) {
                emit('self_loop', {
                  id: task.id, target: task.retryTarget, attempt: attempt,
                  reason: result.feedback || result.error || 'verification rejected'
                });
                return {
                  status: 'retry', target: task.retryTarget,
                  feedback: result.feedback || result.error || '',
                  started: firstStart, ended: now()
                };
              }
              if (result.retryable && attempt < task.maxAttempts) {
                feedback = result.feedback || result.error || '';
                emit('retry', { id: task.id, attempt: attempt, reason: feedback });
                continue;
              }
              throw new Error(result.error || result.feedback || 'task rejected');
            }
            emit('task_success', { id: task.id, attempt: attempt, worker: worker.id });
            return {
              status: 'success', output: result,
              started: firstStart, ended: now()
            };
          } catch (err) {
            clearTimeout(timer);
            if (attempt < task.maxAttempts && task.retryable !== false && budget.used < budget.limit && now() < deadlineAt) {
              feedback = err && err.message ? err.message : String(err);
              emit('retry', { id: task.id, attempt: attempt, reason: feedback });
              continue;
            }
            emit('task_failed', {
              id: task.id, attempt: attempt, worker: worker.id,
              error: err && err.message ? err.message : String(err)
            });
            return {
              status: 'failed', error: err && err.message ? err.message : String(err),
              started: firstStart, ended: now()
            };
          }
        }
      } finally {
        worker.load = Math.max(0, worker.load - 1);
        worker.busyMs += Math.max(0, now() - started);
      }
    }

    async function run(inputTasks) {
      var tasks = (inputTasks || []).map(function (t, i) {
        return {
          id: String(t.id || ('task-' + (i + 1))),
          role: String(t.role || 'general'),
          deps: (t.deps || []).map(String),
          priority: Number(t.priority) || 0,
          payload: t.payload || {},
          maxAttempts: Math.max(1, Math.floor(Number(t.maxAttempts) || 3)),
          retryable: t.retryable !== false,
          retryTarget: t.retryTarget ? String(t.retryTarget) : null,
          handler: t.handler,
          state: 'pending', readyAt: now(), attempts: 0,
          feedback: t.feedback || null, output: null
        };
      });
      var byId = Object.create(null);
      tasks.forEach(function (t) {
        if (byId[t.id]) fail('task id 重复: ' + t.id);
        byId[t.id] = t;
      });
      tasks.forEach(function (t) {
        t.deps.forEach(function (d) { if (!byId[d]) fail('依赖任务不存在: ' + t.id + ' -> ' + d); });
        if (t.retryTarget && !byId[t.retryTarget]) fail('retryTarget 不存在: ' + t.id + ' -> ' + t.retryTarget);
      });
      var visiting = new Set(), visited = new Set();
      function visit(id) {
        if (visiting.has(id)) fail('DAG 存在循环: ' + id);
        if (visited.has(id)) return;
        visiting.add(id);
        byId[id].deps.forEach(visit);
        visiting.delete(id); visited.add(id);
      }
      tasks.forEach(function (t) { visit(t.id); });
      var running = new Map();
      var startedAt = now();
      var deadlineAt = startedAt + maxDurationMs;
      var budgetLimit = typeof o.maxTotalAttempts === 'number' && o.maxTotalAttempts > 0
        ? Math.floor(o.maxTotalAttempts) : tasks.reduce(function (sum, t) { return sum + t.maxAttempts; }, 0);
      var budget = { used: 0, limit: budgetLimit };
      var selfLoopsBefore = selfLoops;

      function markBlocked() {
        var changed = true;
        while (changed) {
          changed = false;
          tasks.forEach(function (t) {
            if (t.state !== 'pending') return;
            if (t.attempts >= t.maxAttempts || budget.used >= budget.limit || now() >= deadlineAt) {
              t.state = 'failed';
              t.error = t.attempts >= t.maxAttempts ? 'attempt budget exhausted' : 'global scheduler budget exhausted';
              emit('task_failed', { id: t.id, error: t.error });
              changed = true;
              return;
            }
            var bad = t.deps.some(function (d) {
              var dep = byId[d];
              return !dep || dep.state === 'failed' || dep.state === 'skipped';
            });
            if (bad) {
              t.state = 'skipped';
              emit('task_skipped', { id: t.id });
              changed = true;
            }
          });
        }
      }

      function launch(task, worker) {
        task.state = 'running';
        var tracked = executeTask(task, worker, budget, deadlineAt);
        running.set(task.id, tracked);
        tracked.then(function (result) {
          running.delete(task.id);
          if (result.status === 'success') {
            task.state = 'success';
            task.output = result.output;
            task.latencyMs = Math.max(0, result.ended - result.started);
            worker.completed += 1;
          } else if (result.status === 'retry') {
            selfLoops += 1;
            var target = byId[result.target];
            if (target && target.state !== 'running') {
              target.state = 'pending';
              target.feedback = result.feedback;
              target.readyAt = now();
            }
            task.state = 'pending';
            task.feedback = result.feedback;
            task.readyAt = now();
          } else {
            task.state = 'failed';
            task.error = result.error;
          }
        });
      }

      while (true) {
        markBlocked();
        var ready = tasks.filter(function (t) {
          if (t.state !== 'pending') return false;
          return t.deps.every(function (d) { return byId[d] && byId[d].state === 'success'; });
        });
        ready.sort(function (a, b) {
          var pa = priorityOf(a), pb = priorityOf(b);
          if (pb !== pa) return pb - pa;
          return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
        });

        for (var i = 0; i < ready.length; i++) {
          if (running.size >= maxConcurrent) break;
          var task = ready[i];
          var worker = pickWorker(task);
          if (!worker) continue;
          launch(task, worker);
        }

        if (running.size === 0) {
          var pending = tasks.filter(function (t) { return t.state === 'pending'; });
          if (!pending.length) break;
          pending.forEach(function (t) {
            t.state = 'failed';
            t.error = 'no eligible worker';
            emit('task_failed', { id: t.id, error: t.error });
          });
          break;
        }
        await Promise.race(running.values());
      }

      var endedAt = now();
      var success = tasks.filter(function (t) { return t.state === 'success'; }).length;
      var failed = tasks.filter(function (t) { return t.state === 'failed'; }).length;
      var skipped = tasks.filter(function (t) { return t.state === 'skipped'; }).length;
      var latencies = tasks.filter(function (t) { return t.state === 'success'; })
        .map(function (t) { return t.latencyMs || 0; });
      var makespan = Math.max(0, endedAt - startedAt);
      var outputs = Object.create(null);
      tasks.forEach(function (t) { if (t.state === 'success') outputs[t.id] = t.output; });
      return {
        ok: failed === 0 && skipped === 0,
        metrics: {
          tasks: tasks.length, success: success, failed: failed, skipped: skipped,
          successRate: tasks.length ? success / tasks.length : 1,
          makespanMs: makespan,
          throughputPerSec: makespan > 0 ? success / (makespan / 1000) : 0,
          avgLatencyMs: latencies.length ? latencies.reduce(function (a, b) { return a + b; }, 0) / latencies.length : 0,
          attempts: budget.used,
          retries: Math.max(0, budget.used - tasks.length),
          selfLoops: selfLoops - selfLoopsBefore,
          workers: workers.map(function (w) {
            return { id: w.id, role: w.role, completed: w.completed, busyMs: w.busyMs };
          })
        },
        tasks: tasks.map(function (t) {
          return {
            id: t.id, role: t.role, state: t.state, attempts: t.attempts,
            latencyMs: t.latencyMs || 0, output: t.output, error: t.error || null
          };
        }),
        outputs: outputs,
        trace: trace.slice()
      };
    }

    return { run: run, workers: workers };
  }

  function createDemoTasks(count) {
    var n = Math.max(1, Number(count) || 1);
    var tasks = [];
    for (var i = 0; i < n; i++) {
      var k = i + 1;
      tasks.push({ id: 'plan-' + k, role: 'planner', priority: 50, deps: [], payload: { index: k } });
      tasks.push({ id: 'data-' + k, role: 'data', priority: 40, deps: ['plan-' + k], payload: { index: k } });
      tasks.push({ id: 'compute-' + k, role: 'compute', priority: 30, deps: ['data-' + k], payload: { index: k } });
      tasks.push({
        id: 'verify-' + k, role: 'verify', priority: 20, deps: ['compute-' + k],
        retryTarget: 'compute-' + k, maxAttempts: 3,
        payload: { index: k, failFirstVerify: i % 6 === 0 }
      });
      tasks.push({ id: 'report-' + k, role: 'report', priority: 10, deps: ['verify-' + k], payload: { index: k } });
    }
    return tasks;
  }

  function createDemoHandlers(options) {
    var o = options || {};
    var sleep = typeof o.sleep === 'function' ? o.sleep : defaultSleep;
    return {
      planner: async function (task) {
        await sleep(10 + (task.payload.index % 3));
        return { ok: true, output: { question: '今晚能看到多少颗星？', index: task.payload.index } };
      },
      data: async function (task) {
        await sleep(18 + (task.payload.index % 4) * 4);
        return { ok: true, output: { catalog: 'HYG v4.0', rows: 109400, index: task.payload.index } };
      },
      compute: async function (task, ctx) {
        await sleep(28 + (task.payload.index % 5) * 7);
        return {
          ok: true,
          output: {
            index: task.payload.index,
            predicted: 3 + (task.payload.index % 7),
            simulated: true,
            evidence_source: 'synthetic_demo_not_observation',
            repaired: !!ctx.feedback,
            feedback: ctx.feedback || null
          }
        };
      },
      verify: async function (task, ctx) {
        await sleep(16 + (task.payload.index % 3));
        if (task.payload.failFirstVerify && ctx.attempt === 1) {
          return { ok: false, retryable: true, feedback: '独立复核发现预测卡与计算输出不一致，退回重算' };
        }
        return { ok: true, output: { verified: true, attempt: ctx.attempt, index: task.payload.index } };
      },
      report: async function (task) {
        await sleep(12 + (task.payload.index % 2) * 4);
        return { ok: true, output: { report: ' observation plan ready ', index: task.payload.index } };
      }
    };
  }

  return {
    createScheduler: createScheduler,
    createDemoTasks: createDemoTasks,
    createDemoHandlers: createDemoHandlers,
    defaultWorkers: defaultWorkers,
    defaultSleep: defaultSleep
  };
});
