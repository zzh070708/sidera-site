'use strict';
var R = require('../core/research.js');
var pass = 0, fail = 0;
function ok(name, value) {
  if (value) pass++;
  else { fail++; console.log('FAIL ' + name); }
}
function throws(name, fn) {
  try { fn(); fail++; console.log('FAIL ' + name + ' did not throw'); }
  catch (e) { pass++; }
}
function near(name, got, want, eps) {
  ok(name, Math.abs(got - want) <= (eps || 1e-9));
}
function prediction(starId, visible) {
  return { star_id: starId, hyg_id: Number(starId.split(':')[1]), catalog_index: 0,
    ra: 100, dec: 20, altitude: 45, azimuth: 120, magnitude: 5, effective_magnitude: 5.2,
    limiting_magnitude: 6, k_extinction: 0.26, predicted_visible: visible };
}
function obs(card, starId, state, id, extra) {
  return Object.assign({ observation_id: id, card_id: card.card_id, observer_id: 'observer-A',
    star_id: starId, state: state, observed_at: '2026-11-13T14:10:00.000Z',
    cloud: 'clear', moon: 'none', dark_adaptation_min: 25, method: 'point',
    window: 'fist', obstruction: 'none', nelm: 5.5 }, extra || {});
}
(async function () {
  ok('stableStringify', R.stableStringify({ b: 2, a: [1, { d: 4, c: 3 }] }) === '{"a":[1,{"c":3,"d":4}],"b":2}');
  near('sha256.abc', parseInt((await R.sha256('abc')).slice(0, 8), 16), parseInt('ba7816bf', 16), 0);
  ok('stableStarId', R.stableStarId(123) === 'HYG v4.0:123');
  ok('localToUtc', R.localToUtc('2026-11-13', '22:10', '+08:00') === '2026-11-13T14:10:00.000Z');
  ok('localToUtc.Z', R.localToUtc('2026-11-13', '22:10', 'Z') === '2026-11-13T22:10:00.000Z');
  throws('calendar.invalid', function () { R.localToUtc('2026-02-29', '22:10', '+08:00'); });
  ok('calendar.leap', R.localToUtc('2024-02-29', '22:10', '+08:00') === '2024-02-29T14:10:00.000Z');
  throws('timezone.invalid', function () { R.localToUtc('2026-11-13', '22:10', '+15:00'); });
  throws('time.invalid', function () { R.localToUtc('2026-11-13', '24:10', '+08:00'); });

  var batch = R.createBatch({ batch_id: 'B1', created_at: '2026-11-01T00:00:00.000Z',
    observation_date: '2026-11-13', timezone: '+08:00', catalog_version: 'HYG v4.0',
    catalog_hash: 'catalog-hash', model_version: 'test-model-v1',
    model_parameters: { k_extinction: 0.26, altitude_gate_sin: 0.01 },
    target_star_ids: ['HYG v4.0:1', 'HYG v4.0:2', 'HYG v4.0:3', 'HYG v4.0:4'],
    selection_rule: 'fixed target list', preregistered_metrics: ['accuracy', 'precision', 'recall'],
    sites: [
      { site_id: 'SITE-A', latitude: 41.1, longitude: 121.1, coordinate_source: 'GPS', bortle: 4, limiting_magnitude: 5.6 },
      { site_id: 'SITE-B', latitude: 39.9, longitude: 116.4, coordinate_source: 'map', bortle: 8, limiting_magnitude: 4.1 }
    ], data_origin: 'simulated_demo' });
  var card = await R.freezeCard({ batch: batch, card_id: 'CARD-A', site_id: 'SITE-A',
    generated_at: '2026-11-01T00:01:00.000Z', prediction_at: '2026-11-13T14:00:00.000Z',
    target_predictions: [prediction('HYG v4.0:1', true), prediction('HYG v4.0:2', true),
      prediction('HYG v4.0:3', false), prediction('HYG v4.0:4', false)], complete_window: false });
  ok('card.hash', (await R.verifyCard(card)).valid);
  ok('card.frozen', Object.isFrozen(card) && Object.isFrozen(card.target_predictions));
  ok('card.tamper', !(await R.verifyCard(Object.assign({}, card, { limiting_magnitude: 9 }))).valid);
  var badCard = Object.assign({}, card, { target_predictions: card.target_predictions.slice(1) });
  try { await R.freezeCard({ batch: batch, card_id: 'BAD', site_id: 'SITE-A', generated_at: '2026-11-01T00:01:00.000Z',
    prediction_at: '2026-11-13T14:00:00.000Z', target_predictions: badCard.target_predictions }); fail++; console.log('FAIL card.targetSet'); }
  catch (e) { pass++; }
  var blind = R.makeBlindCard(card);
  ok('blind.noLeak', JSON.stringify(blind).indexOf('predicted_visible') < 0 && JSON.stringify(blind).indexOf('model_parameters') < 0);
  throws('blind.reject', function () { R.assertBlindSafe({ nested: { predicted_visible: true } }); });
  throws('blind.rejectBortle', function () { R.assertBlindSafe({ bortle: 4 }); });

  var midnightCard = await R.freezeCard({ batch: batch, card_id: 'CARD-MIDNIGHT', site_id: 'SITE-A',
    generated_at: '2026-11-01T00:01:00.000Z', prediction_at: '2026-11-13T15:50:00.000Z',
    target_predictions: card.target_predictions });
  ok('conditions.crossMidnight', R.evaluateConditions(midnightCard, obs(midnightCard, 'HYG v4.0:1', 'seen', 'O0', {
    observed_at: '2026-11-13T16:05:00.000Z' })).conditionValid);
  ok('conditions.edge30', R.evaluateConditions(card, obs(card, 'HYG v4.0:1', 'seen', 'O0', {
    observed_at: '2026-11-13T14:30:00.000Z' })).conditionValid);
  var nextDay = R.evaluateConditions(card, obs(card, 'HYG v4.0:1', 'seen', 'O0', {
    observed_at: '2026-11-14T14:00:00.000Z' }));
  ok('conditions.nextDaySameClock', !nextDay.conditionValid && nextDay.invalid_reasons.indexOf('observation_date_mismatch') >= 0);
  var invalid = obs(card, 'HYG v4.0:2', 'seen', 'O6', { moon: 'some', dark_adaptation_min: 0, observer_id: 'observer-B' });
  ok('validateObservation.reasons', R.validateObservation(card, invalid).invalid_reasons.length === 2);
  throws('validateObservation.star', function () { R.validateObservation(card, obs(card, 'HYG v4.0:999', 'seen', 'OX')); });

  var rows = [
    obs(card, 'HYG v4.0:1', 'seen', 'O1'),
    obs(card, 'HYG v4.0:2', 'not_seen', 'O2'),
    obs(card, 'HYG v4.0:3', 'seen', 'O3'),
    obs(card, 'HYG v4.0:4', 'not_seen', 'O4'),
    obs(card, 'HYG v4.0:4', 'unknown', 'O5', { observer_id: 'observer-B' }),
    invalid
  ];
  var analysis = R.analyzeCard(card, rows);
  ok('counts.TP', analysis.counts.TP === 1);
  ok('counts.FP', analysis.counts.FP === 1);
  ok('counts.FN', analysis.counts.FN === 1);
  ok('counts.TN', analysis.counts.TN === 1);
  ok('counts.unknown', analysis.counts.unknown === 1);
  ok('counts.invalid', analysis.counts.invalid_condition === 1);
  ok('metrics', analysis.n_classified === 4 && analysis.accuracy === 0.5 && analysis.precision === 0.5 && analysis.recall === 0.5);
  ok('m1.notCompleteWindow', analysis.m1 === null);
  var fullCard = await R.freezeCard({ batch: batch, card_id: 'CARD-FULL', site_id: 'SITE-A',
    generated_at: '2026-11-01T00:01:00.000Z', prediction_at: '2026-11-13T14:00:00.000Z',
    target_predictions: card.target_predictions, complete_window: true });
  ok('m1.match', R.analyzeCard(fullCard, rows.map(function (r) { return Object.assign({}, r, { card_id: 'CARD-FULL' }); })).m1.verdict === 'match');
  var batchAnalysis = R.analyzeBatch([card, fullCard], rows.concat(rows.map(function (r) { return Object.assign({}, r, { card_id: 'CARD-FULL' }); })));
  ok('batch.total', batchAnalysis.n_classified === 8 && batchAnalysis.sample_boundary.indexOf('独立夜晚') > 0);

  /* B1：第四态 not_looked 不得进入 TP/FN/TN */
  var nl = R.analyzeCard(card, [
    obs(card, 'HYG v4.0:1', 'not_looked', 'NL1'),
    obs(card, 'HYG v4.0:2', 'not_looked', 'NL2')
  ]);
  ok('not_looked.count', nl.counts.not_looked === 2);
  ok('not_looked.no_tp', nl.counts.TP === 0);
  ok('not_looked.no_fn', nl.counts.FN === 0);
  ok('not_looked.no_tn', nl.counts.TN === 0);
  ok('not_looked.n_classified', nl.n_classified === 0);

  /* B1：全卡「未扫视」时覆盖度必须为假。（若 B1-5 未改，此处会判成 match） */
  var nlFull = R.analyzeCard(fullCard, [
    obs(fullCard, 'HYG v4.0:1', 'not_looked', 'NLF-1'),
    obs(fullCard, 'HYG v4.0:2', 'not_looked', 'NLF-2'),
    obs(fullCard, 'HYG v4.0:3', 'not_looked', 'NLF-3'),
    obs(fullCard, 'HYG v4.0:4', 'not_looked', 'NLF-4')
  ]);
  ok('not_looked.coverage_false', nlFull.m1.coverage_complete === false);
  ok('not_looked.verdict_insufficient', nlFull.m1.verdict === 'insufficient_data');

  var imported = R.importObservations([], [rows[0], rows[0]]);
  ok('import.exactDuplicate', imported.stats.imported === 1 && imported.stats.duplicates === 1);
  throws('import.conflict', function () { R.importObservations(imported.observations, [Object.assign({}, rows[0], { state: 'not_seen' })]); });
  var corrected = R.importObservations(imported.observations, [obs(card, 'HYG v4.0:1', 'not_seen', 'O1-C1', {
    correction_of: 'O1', correction_reason: 'transcription correction', observed_at: '2026-11-13T14:11:00.000Z' })]);
  ok('import.appendOnly', corrected.observations.length === 2 && corrected.observations[0].state === 'seen');
  ok('import.correctionWins', R.analyzeCard(card, corrected.observations).counts.FN === 1 && R.analyzeCard(card, corrected.observations).counts.TP === 0);
  var corrected2 = R.importObservations(corrected.observations, [obs(card, 'HYG v4.0:1', 'seen', 'O1-C2', {
    correction_of: 'O1-C1', correction_reason: 'second correction', observed_at: '2026-11-13T14:09:00.000Z' })]);
  ok('import.deepCorrectionWins', R.analyzeCard(card, corrected2.observations).counts.TP === 1);
  throws('import.missingParent', function () { R.importObservations([], [obs(card, 'HYG v4.0:1', 'seen', 'OX', { correction_of: 'MISSING', correction_reason: 'x' })]); });

  var baselineResult = await R.runRetestSkill({ card: card, observations: rows });
  ok('skill.baseline', baselineResult.status === 'rule_baseline' && baselineResult.validation.valid);
  ok('skill.evidence', baselineResult.suggestion.evidence.length === 3 && baselineResult.suggestion.requires_human_approval);
  var invalidOnly = await R.runRetestSkill({ card: card, observations: [invalid] });
  ok('skill.insufficientConditions', invalidOnly.validation.valid && invalidOnly.suggestion.validity === 'invalid_condition');
  var cleanRows = rows.slice(0, 4).map(function (r, i) { return Object.assign({}, r, { state: i < 2 ? 'seen' : 'not_seen' }); });
  var clean = await R.runRetestSkill({ card: card, observations: cleanRows });
  ok('skill.noDiscrepancy', clean.validation.valid && clean.suggestion.evidence.length === 0 && clean.suggestion.hypotheses.length === 0);
  var badAI = JSON.parse(JSON.stringify(baselineResult.suggestion));
  badAI.evidence[0].record_id = 'DOES-NOT-EXIST';
  var rejected = await R.runRetestSkill({ card: card, observations: rows, generate: function () { return JSON.stringify(badAI); } });
  ok('skill.rejectBadReference', rejected.status === 'rejected' && rejected.validation.valid === false);
  var badField = JSON.parse(JSON.stringify(baselineResult.suggestion));
  badField.evidence[0].fields.nonexistent = 1;
  ok('skill.rejectBadField', !R.validateSuggestion(badField, { card: card, observations: rows }).valid);
  var tampered = JSON.parse(JSON.stringify(baselineResult.suggestion));
  tampered.evidence[0].fields.state = 'seen';
  ok('skill.rejectTamperedValue', !R.validateSuggestion(tampered, { card: card, observations: rows }).valid);
  var badModel = JSON.parse(JSON.stringify(baselineResult.suggestion));
  badModel.model_parameters = { k_extinction: 0 };
  ok('skill.rejectModelChange', !R.validateSuggestion(badModel, { card: card, observations: rows }).valid);
  var accepted = R.recordDecision({ case_id: baselineResult.suggestion.case_id, suggestion: baselineResult.suggestion, context: { card: card, observations: rows } },
    { decision: 'accept', reviewer_id: 'human-1', decided_at: '2026-11-28T10:00:00.000Z' });
  ok('decision.accept', accepted.decision === 'accept' && Object.isFrozen(accepted));
  var rejectedDecision = R.recordDecision({ case_id: baselineResult.suggestion.case_id, suggestion: baselineResult.suggestion, context: { card: card, observations: rows } },
    { decision: 'reject', reviewer_id: 'human-1', decided_at: '2026-11-28T10:00:00.000Z', reason: 'need independent retest' });
  ok('decision.reject', rejectedDecision.decision === 'reject' && !rejectedDecision.modified_suggestion);
  throws('decision.modifyInvalid', function () { R.recordDecision({ case_id: baselineResult.suggestion.case_id, suggestion: baselineResult.suggestion, context: { card: card, observations: rows } },
    { decision: 'modify', reviewer_id: 'human-1', decided_at: '2026-11-28T10:00:00.000Z', reason: 'edit', modified_suggestion: badAI }); });


  var asymmetric = R.analyzeCard(card, [obs(card, 'HYG v4.0:3', 'seen', 'ASYM-FP')]);
  ok('counts.falsePositiveDirection', asymmetric.counts.FP === 1 && asymmetric.counts.FN === 0);
  var invalidNumbers = ['25', 'Infinity', 'abc', '', null];
  invalidNumbers.forEach(function (value) {
    throws('validateObservation.rejectDark.' + String(value), function () {
      R.validateObservation(card, obs(card, 'HYG v4.0:1', 'seen', 'BAD-DARK', { dark_adaptation_min: value }));
    });
  });
  var auditOnly = R.analyzeCard(card, [obs(card, 'HYG v4.0:1', 'seen', 'AUDIT', { observer_id: '', nelm: null })]);
  ok('counts.auditExcluded', auditOnly.counts.audit_incomplete === 1 && auditOnly.n_classified === 0 && auditOnly.accuracy === null);
  var multiObserver = R.analyzeCard(fullCard, [
    obs(fullCard, 'HYG v4.0:1', 'seen', 'M1-A'),
    obs(fullCard, 'HYG v4.0:1', 'seen', 'M1-B', { observer_id: 'observer-B' }),
    obs(fullCard, 'HYG v4.0:2', 'seen', 'M1-C'),
    obs(fullCard, 'HYG v4.0:3', 'not_seen', 'M1-D'),
    obs(fullCard, 'HYG v4.0:4', 'not_seen', 'M1-E')
  ]);
  ok('m1.uniqueStars', multiObserver.m1.observed_total === 2 && multiObserver.m1.verdict === 'match');
  ok('m1.missingCoverage', R.analyzeCard(fullCard, [obs(fullCard, 'HYG v4.0:1', 'seen', 'M1-ONLY')]).m1.verdict === 'insufficient_data');
  throws('import.crossCardCorrection', function () {
    R.importObservations([rows[0]], [obs(fullCard, 'HYG v4.0:1', 'not_seen', 'CROSS', { correction_of: 'O1', correction_reason: 'x' })]);
  });
  throws('import.crossObserverCorrection', function () {
    R.importObservations([rows[0]], [obs(card, 'HYG v4.0:1', 'not_seen', 'CROSS-OBS', { observer_id: 'observer-B', correction_of: 'O1', correction_reason: 'x' })]);
  });
  var emptyEvidenceAI = JSON.parse(JSON.stringify(baselineResult.suggestion));
  emptyEvidenceAI.evidence = [];
  ok('skill.rejectHypothesisWithoutEvidence', !R.validateSuggestion(emptyEvidenceAI, { card: card, observations: rows }).valid);
  var nestedLockedAI = JSON.parse(JSON.stringify(baselineResult.suggestion));
  nestedLockedAI.retest_plan.model_parameters = { k_extinction: 0 };
  ok('skill.rejectNestedModelChange', !R.validateSuggestion(nestedLockedAI, { card: card, observations: rows }).valid);
  throws('decision.duplicateCase', function () {
    R.recordDecision({ case_id: baselineResult.suggestion.case_id, suggestion: baselineResult.suggestion, context: { card: card, observations: rows } },
      { decision: 'accept', reviewer_id: 'human-2', decided_at: '2026-11-28T11:00:00.000Z' }, [accepted]);
  });
  throws('decision.revalidateOriginal', function () {
    var bad = JSON.parse(JSON.stringify(baselineResult.suggestion)); bad.evidence = [];
    R.recordDecision({ case_id: 'CASE-BAD', suggestion: bad, context: { card: card, observations: rows } },
      { decision: 'accept', reviewer_id: 'human-1', decided_at: '2026-11-28T11:00:00.000Z' });
  });
  ok('decision.hashBinding', /^[0-9a-f]{64}$/.test(accepted.suggestion_hash) && accepted.card_id === card.card_id && accepted.card_hash === card.card_hash);

  var csvRows = [{ text: '=1+1', note: 'a,b', quote: 'say "hi"', empty: null }];
  var csv = R.toCsv(csvRows, ['text', 'note', 'quote', 'empty']);
  var parsed = R.fromCsv(csv);
  ok('csv.roundTrip', parsed[0].note === 'a,b' && parsed[0].quote === 'say "hi"' && parsed[0].text === "'=1+1" && parsed[0].empty === '');
  throws('csv.unclosed', function () { R.fromCsv('a,b\n"x,y'); });
  console.log('PASS=' + pass + ' FAIL=' + fail);
  process.exit(fail ? 1 : 0);
})().catch(function (e) { console.error(e); process.exit(1); });
