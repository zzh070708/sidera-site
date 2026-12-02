'use strict';
var fs = require('fs');
var path = require('path');
var vm = require('vm');
var P = require('../core/predict.js');
var R = require('../core/research.js');
var pass = 0, fail = 0;
function ok(name, value) {
  if (value) pass++;
  else { fail++; console.log('FAIL ' + name); }
}
function near(name, got, want, eps) { ok(name, Math.abs(got - want) <= (eps || 1e-8)); }
function throws(name, fn) {
  try { fn(); fail++; console.log('FAIL ' + name + ' did not throw'); }
  catch (e) { pass++; }
}
function loadGlobal(file, name) {
  var context = { window: {} };
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), context, { filename: file });
  return context.window[name];
}
function u32(values) {
  var bytes = Buffer.alloc(values.length * 4);
  values.forEach(function (v, i) { bytes.writeUInt32LE(v >>> 0, i * 4); });
  return bytes.toString('base64');
}
(async function () {
  var ms = Date.parse('2026-11-13T14:00:00.000Z');
  var days = (ms - Date.UTC(2000, 0, 1, 12)) / 86400000;
  var gmst = (18.697374558 + 24.06570982441908 * days) % 24;
  var latitude = 41.1, longitude = 121.1;
  var ra = ((gmst + longitude / 15) % 24) * 15;
  var zenith = P.horizontal(ra, latitude, latitude, longitude, ms);
  near('horizontal.zenith.altitude', zenith.altitude, 90);
  near('horizontal.zenith.sin', zenith.sin_altitude, 1);
  var repeat = P.horizontal(ra, latitude, latitude, longitude, ms);
  ok('horizontal.deterministic', JSON.stringify(zenith) === JSON.stringify(repeat));
  throws('horizontal.latitude', function () { P.horizontal(0, 0, 91, 0, ms); });
  throws('horizontal.time', function () { P.horizontal(0, 0, 0, 0, NaN); });


  var j2000 = Date.UTC(2000, 0, 1, 12);
  var identity = P.precessJ2000(123.4, -20.5, j2000);
  near('epoch.precessIdentity.ra', identity.ra, 123.4);
  near('epoch.precessIdentity.dec', identity.dec, -20.5);
  var moved = P.properMotion(0, 0, 3600000, 0, 1);
  near('epoch.properMotion.ra', moved.ra, 1.0, 1e-9);
  near('epoch.properMotion.dec', moved.dec, 0, 1e-9);
  var precessed = P.precessJ2000(0, 0, ms);
  var separation = Math.acos(Math.max(-1, Math.min(1, Math.sin(0) * Math.sin(precessed.dec * Math.PI / 180) + Math.cos(0) * Math.cos(precessed.dec * Math.PI / 180) * Math.cos(precessed.ra * Math.PI / 180)))) * 180 / Math.PI;
  ok('epoch.precessionMagnitude', separation > 0.36 && separation < 0.39);
  var unknownPM = P.equatorialAtDate(10, 20, 1000000, 1000000, ms, false);
  ok('epoch.unknownPMNotInvented', unknownPM.pmra_mas_yr === null && unknownPM.proper_motion_known === false);
  throws('epoch.pmPole', function () { P.properMotion(0, 90, 1, 1, 1); });
  var identity = P.precessionMatrix(Date.UTC(2000, 0, 1, 12));
  ok('epoch.matrixIdentity', identity.every(function (v, i) { return Math.abs(v - (i % 4 === 0 ? 1 : 0)) < 1e-12; }));
  var sampleRA = 101.287, sampleDec = -16.716, samplePMRA = -546.01, samplePMDec = -1223.07;
  var sr = sampleRA * Math.PI / 180, sd = sampleDec * Math.PI / 180;
  var sampleVector = P.propagateVector(Math.cos(sd) * Math.cos(sr), Math.cos(sd) * Math.sin(sr), Math.sin(sd), Math.round(samplePMRA * 1000), Math.round(samplePMDec * 1000), true, ms);
  var sampleExpected = P.equatorialAtDate(sampleRA, sampleDec, samplePMRA, samplePMDec, ms, true);
  near('epoch.vectorRA', (Math.atan2(sampleVector[1], sampleVector[0]) * 180 / Math.PI + 360) % 360, sampleExpected.ra, 1e-9);
  near('epoch.vectorDec', Math.asin(Math.max(-1, Math.min(1, sampleVector[2]))) * 180 / Math.PI, sampleExpected.dec, 1e-9);
  var unknownVector = P.propagateVector(Math.cos(sd) * Math.cos(sr), Math.cos(sd) * Math.sin(sr), Math.sin(sd), 999999, 999999, false, ms);
  var unknownExpected = P.equatorialAtDate(sampleRA, sampleDec, 999999, 999999, ms, false);
  near('epoch.vectorUnknownPMRA', (Math.atan2(unknownVector[1], unknownVector[0]) * 180 / Math.PI + 360) % 360, unknownExpected.ra, 1e-9);
  var distanceVector = P.propagateVector(Math.cos(sd) * Math.cos(sr) * 10, Math.cos(sd) * Math.sin(sr) * 10, Math.sin(sd) * 10, Math.round(samplePMRA * 1000), Math.round(samplePMDec * 1000), true, ms);
  near('epoch.distanceVectorX', distanceVector[0], sampleVector[0], 1e-12);
  near('epoch.distanceVectorY', distanceVector[1], sampleVector[1], 1e-12);
  near('epoch.distanceVectorZ', distanceVector[2], sampleVector[2], 1e-12);
  throws('epoch.zeroVector', function () { P.propagateVector(0, 0, 0, 0, 0, false, ms); });
  throws('epoch.nonFiniteVector', function () { P.propagateVector(Infinity, 0, 0, 0, 0, false, ms); });


  var catalog = { n: 2, catalog_version: 'HYG test', stars_hash: 'test-hash',
    ids: u32([10, 20]), ra_e5: u32([36000000, 18000000]), dec_e5: u32([4199999, 4294967296 - 2000000]) };
  var norm = P.normalizeIndex(catalog);
  ok('catalog.decode', norm.ids[0] === 10 && norm.dec[1] === 4294967296 - 2000000);
  ok('catalog.idOf', P.idOf(catalog, 1) === 'HYG test:20');
  ok('catalog.indexOfId', P.indexOfId(catalog, 'HYG test:20') === 1);
  ok('catalog.missingId', P.indexOfId(catalog, 'HYG test:99') === -1);
  throws('catalog.version', function () { P.indexOfId(catalog, 'HYG v4.0:20'); });
  throws('catalog.length', function () { P.normalizeIndex({ n: 3, ids: catalog.ids, ra_e5: catalog.ra_e5, dec_e5: catalog.dec_e5 }); });
  var preds = P.predictTargets({ catalog: catalog, target_star_ids: ['HYG test:10', 'HYG test:20'],
    prediction_at: new Date(ms).toISOString(), magnitudes: [5, -2],
    site: { latitude: latitude, longitude: longitude, limiting_magnitude: 5.6 }, k: 0.26 });
  near('predict.positiveDec', preds[0].dec_j2000, 41.99999);
  near('predict.negativeDec', preds[1].dec_j2000, -20);
  ok('predict.altitudeGate', preds.every(function (p) { return p.predicted_visible === (p.sin_altitude > 0.01 && p.effective_magnitude <= p.limiting_magnitude); }));
  var visiblePred = P.predictTargets({ catalog: catalog, target_star_ids: ['HYG test:10'],
    prediction_at: new Date(ms).toISOString(), magnitudes: [5],
    site: { latitude: latitude, longitude: longitude, limiting_magnitude: 21 }, k: 0 });
  ok('predict.visible', visiblePred[0].predicted_visible === true && visiblePred[0].effective_magnitude === 5);
  var invisiblePred = P.predictTargets({ catalog: catalog, target_star_ids: ['HYG test:10'],
    prediction_at: new Date(ms).toISOString(), magnitudes: [5],
    site: { latitude: latitude, longitude: longitude, limiting_magnitude: 1 }, k: 0 });
  ok('predict.invisible', invisiblePred[0].predicted_visible === false);
  throws('predict.missingStar', function () { P.predictTargets({ catalog: catalog, target_star_ids: ['HYG test:99'],
    prediction_at: new Date(ms).toISOString(), magnitudes: [5], site: { latitude: 0, longitude: 0, limiting_magnitude: 6 } }); });

  var dataDir = path.join(__dirname, '..', 'data');
  var realCatalog = loadGlobal(path.join(dataDir, 'catalog.js'), 'STAR_CATALOG');
  var stars = loadGlobal(path.join(dataDir, 'stars.js'), 'STAR_DATA');
  ok('catalog.count', realCatalog.n === 109400 && stars.n === realCatalog.n);
  ok('catalog.properMotionArrays', realCatalog.pmra_mas_e3 && realCatalog.pmdec_mas_e3 && realCatalog.pm_known && Buffer.from(realCatalog.pm_known, 'base64').length === realCatalog.n);
  ok('stars.properMotionArrays', Buffer.from(stars.pmra_mas_e3, 'base64').length === stars.n * 4 && Buffer.from(stars.pmdec_mas_e3, 'base64').length === stars.n * 4 && Buffer.from(stars.pm_known, 'base64').length === stars.n);
  ok('stars.properMotionKnown', Buffer.from(stars.pm_known, 'base64').every(function (v) { return v === 1; }));

  ok('catalog.hash', realCatalog.catalog_hash === '8e3ff9e67445e558a759b117910850cff1b1d4d492f45f715c2ee2db3d869bac');
  ok('catalog.alignment', P.idOf(realCatalog, 0) === realCatalog.catalog_version + ':' + P.normalizeIndex(realCatalog).ids[0]);
  var magBytes = Uint8Array.from(Buffer.from(stars.mag, 'base64'));
  var demo = P.selectDemoTargets(realCatalog, magBytes);
  ok('catalog.demoTargets', demo.length === 8 && new Set(demo).size === 8);
  var demoPreds = P.predictTargets({ catalog: realCatalog, target_star_ids: demo,
    prediction_at: '2026-11-13T14:00:00.000Z', magnitudes: magBytes,
    site: { latitude: 41.1, longitude: 121.1, limiting_magnitude: 5.6 }, k: 0.26 });
  ok('catalog.demoPredictions', demoPreds.length === 8 && demoPreds.every(function (p) {
    return Number.isFinite(p.ra) && Number.isFinite(p.dec) && Number.isFinite(p.ra_j2000) && Number.isFinite(p.altitude) &&
      Number.isFinite(p.azimuth) && typeof p.predicted_visible === 'boolean';
  }));
  console.log('PASS=' + pass + ' FAIL=' + fail);
  process.exit(fail ? 1 : 0);
})().catch(function (e) { console.error(e); process.exit(1); });
