import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:motorscope_app/api.dart';
import 'package:motorscope_app/screens/charts.dart';
import 'package:motorscope_app/screens/control.dart';
import 'package:motorscope_app/screens/overview.dart';
import 'package:motorscope_app/theme.dart';
import 'package:motorscope_app/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

Map<String, dynamic> packet({int seq = 5, String status = 'anomaly'}) => {
  'seq': seq,
  't': 1797065451322,
  'status': status,
  'status_tr': status == 'anomaly' ? 'ANOMALİ' : 'NORMAL',
  'motor': {'state': 'running', 'state_tr': 'ÇALIŞIYOR', 'duty': 60, 'monitored': true, 'calibrated': true},
  'sensors': {'current_ma': 98.5, 'voltage_v': 12.66, 'motor_c': 31.2, 'vibration': 1.4, 'rpm_est': 64},
  'labels': [
    {'code': 'imbalance', 'name': 'DENGESİZLİK'},
  ],
  'reasons': [
    {'code': 'imbalance', 'text': '1× akım bileşeni p=1e-6'},
  ],
  'hints': [
    {'code': 'level', 'name': 'OLASI AŞIRI YÜK', 'text': 'akım ×1,18'},
  ],
  'suspect': [],
  'ai': {
    'pct': 120.0,
    'partial': false,
    'top': ['motor akımı +3σ'],
  },
  'quality': [],
  'message': 'motor %60',
};

Map<String, dynamic> livePayload(int fromSeq, int n, {String status = 'anomaly'}) => {
  'current': packet(seq: fromSeq + n - 1, status: status),
  'points': [
    for (var i = 0; i < n; i++)
      {'seq': fromSeq + i, 't': 1797065451322 + i * 500, 'status': status, 'duty': 60, 'current_ma': 98.0},
  ],
  'control': false,
};

http.Response res(String body, int code) => http.Response.bytes(utf8.encode(body), code);

Widget host(Widget w) => MaterialApp(
  theme: buildTheme(),
  home: Scaffold(body: w),
);

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('packet parsing and point buffer', () {
    final ms = MotorScope();
    ms.ingest(livePayload(1, 3));
    expect(ms.live.status, 'anomaly');
    expect(ms.live.labels.single.name, 'DENGESİZLİK');
    expect(ms.live.hints.single.text, 'akım ×1,18');
    expect(ms.live.motor.duty, 60);
    expect(ms.live.aiPct, 120);
    expect(ms.points.length, 3);
    ms.ingest(livePayload(3, 3)); // overlap: only seq 4, 5 are new
    expect(ms.points.map((p) => p.seq), [1, 2, 3, 4, 5]);
    ms.ingest(livePayload(1, 2)); // server restarted (seq went back)
    expect(ms.points.map((p) => p.seq), [1, 2]);
  });

  test('a restarted server is noticed by its run id even when its sequence is already higher', () {
    final ms = MotorScope();
    ms.ingest(livePayload(1, 3)..['run'] = 'aaaa');
    ms.ingest(livePayload(100, 2)..['run'] = 'bbbb'); // new run: points filtered by our old cursor are dropped
    expect(ms.points, isEmpty);
    ms.ingest(livePayload(1, 101)..['run'] = 'bbbb'); // next poll (since=0): the whole buffer of the new run
    expect(ms.points.first.seq, 1);
    expect(ms.points.length, 101);
  });

  Map<String, dynamic> alarm(int id) => {
    'id': id,
    'start': 1797065451322,
    'end': null,
    'names': ['AŞIRI YÜK'],
    'reason': 'akım ×1,3',
    'duty': 60,
    'max_ai': 90.0,
    'active': true,
    'last': 1797065451322,
  };

  test('a poll answer sent before login does not erase the new token', () async {
    final pending = Completer<http.Response>();
    final client = MockClient((req) async {
      if (req.url.path == '/api/login') return res(jsonEncode({'token': 'T'}), 200);
      return pending.future; // /api/live sent without a token, answered late with control:false
    });
    final ms = MotorScope(client: client)..server = 'http://x';
    final p = ms.poll();
    expect(await ms.login('2468'), isNull);
    pending.complete(res(jsonEncode(livePayload(1, 1)), 200));
    await p;
    expect(ms.hasControl, isTrue);
    ms.ingest(livePayload(2, 1)); // an answer about the current token saying "no control" does clear it
    expect(ms.hasControl, isFalse);
  });

  test('late answer of the previous server is dropped after a server change', () async {
    final pending = Completer<http.Response>();
    final client = MockClient((req) async {
      if (req.url.host == 'old') return pending.future;
      return Completer<http.Response>().future; // new server: never answers in this test
    });
    final ms = MotorScope(client: client)..server = 'http://old';
    final p = ms.poll();
    await ms.setServer('http://new');
    pending.complete(res(jsonEncode(livePayload(1, 5)), 200));
    await p;
    expect(ms.points, isEmpty);
    ms.stopPolling();
  });

  test('alarm notifications resume after a server restart', () async {
    var ids = [7];
    final client = MockClient(
      (req) async => res(
        jsonEncode({
          'alarms': [for (final i in ids) alarm(i)],
        }),
        200,
      ),
    );
    final ms = MotorScope(client: client)..server = 'http://x';
    final seen = <int>[];
    final sub = ms.newAlarms.listen((a) => seen.add(a.id));
    ms.ingest(livePayload(1, 50));
    await ms.pollAlarms();
    ms.ingest(livePayload(1, 2)); // server restarted: live sequence and alarm ids start again
    ids = [1];
    await ms.pollAlarms();
    await Future<void>.delayed(Duration.zero);
    expect(seen, [7, 1]);
    await sub.cancel();
  });

  test('url normalisation', () {
    expect(MotorScope.normalize('abc.trycloudflare.com/'), 'https://abc.trycloudflare.com');
    expect(MotorScope.normalize(' http://192.168.1.5:8800 '), 'http://192.168.1.5:8800');
  });

  test('login, command and emergency stop without PIN', () async {
    final calls = <String>[];
    final client = MockClient((req) async {
      calls.add('${req.method} ${req.url.path}');
      if (req.url.path == '/api/login') {
        final pin = jsonDecode(req.body)['pin'];
        return pin == '2468' ? res(jsonEncode({'token': 'T'}), 200) : res(jsonEncode({'detail': 'PIN yanlış'}), 401);
      }
      if (req.url.path == '/api/control') {
        final b = jsonDecode(req.body);
        if (b['action'] == 'calibrate') expect(b['cal_seconds'], 60);
        if (b['token'] != 'T') return res(jsonEncode({'detail': 'kontrol için PIN gerekli'}), 401);
        return res(jsonEncode({'ok': true, 'message': 'motor %${b['duty']}'}), 200);
      }
      if (req.url.path == '/api/estop') return res(jsonEncode({'ok': true}), 200);
      return http.Response.bytes(utf8.encode(jsonEncode(livePayload(1, 1))), 200);
    });
    final ms = MotorScope(client: client)..server = 'http://x';
    expect(await ms.login('1111'), 'PIN yanlış');
    expect(ms.hasControl, isFalse);
    expect((await ms.command('speed', duty: 60)).ok, isFalse);
    expect(await ms.login('2468'), isNull);
    final r = await ms.command('speed', duty: 60);
    expect(r.ok, isTrue);
    expect(r.message, 'motor %60');
    expect((await ms.command('calibrate', calSeconds: 60)).ok, isTrue);
    ms.lock();
    expect((await ms.emergencyStop()).ok, isTrue);
    expect(calls, contains('POST /api/estop'));
  });

  testWidgets('status card shows anomaly name, reason and yellow hint', (t) async {
    final p = LivePacket.fromJson(packet());
    await t.pumpWidget(host(StatusCard(p: p, connected: true)));
    expect(find.text('ANOMALİ'), findsOneWidget);
    expect(find.text('DENGESİZLİK'), findsOneWidget);
    expect(find.textContaining('1× akım'), findsOneWidget);
    expect(find.textContaining('OLASI AŞIRI YÜK'), findsOneWidget);
    expect(Pal.status('anomaly'), Pal.bad);
    await t.pumpWidget(host(StatusCard(p: p, connected: false)));
    expect(find.text('BAĞLANTI YOK'), findsOneWidget);
  });

  testWidgets('mixed calibration fits phone and labels the virtual sensor', (t) async {
    t.view.physicalSize = const Size(360, 850);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final data = livePayload(1, 1, status: 'idle');
    data['current']['message'] = 'ADXL SANAL · Kalibrasyon sürüyor, motora dokunmayın';
    data['current']['motor']['state'] = 'calibrating';
    data['current']['motor']['state_tr'] = 'KALİBRASYON';
    final ms = MotorScope()..ingest(data);
    ms.connected = true;
    await t.pumpWidget(host(ControlScreen(ms: ms)));
    expect(t.takeException(), isNull);
    await t.pumpWidget(host(OverviewScreen(ms: ms, goTo: (_) {})));
    expect(t.takeException(), isNull);
    expect(find.textContaining('Sanal ADXL'), findsWidgets);
  });

  testWidgets('control is locked without PIN; stop stays available', (t) async {
    t.view.physicalSize = const Size(1200, 2400);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final ms = MotorScope()..ingest(livePayload(1, 1, status: 'normal'));
    ms.connected = true;
    await t.pumpWidget(host(ControlScreen(ms: ms)));
    expect(find.text('Kontrol kilitli'), findsOneWidget);
    final start = t.widget<FilledButton>(
      find.ancestor(of: find.text('Hızı uygula'), matching: find.byWidgetPredicate((w) => w is FilledButton)),
    );
    expect(start.onPressed, isNull);
    final stop = t.widget<OutlinedButton>(
      find.ancestor(of: find.text('Durdur'), matching: find.byWidgetPredicate((w) => w is OutlinedButton)),
    );
    expect(stop.onPressed, isNotNull);
    ms.token = 'T';
    await t.pumpWidget(host(ControlScreen(ms: ms)));
    await t.pump();
    expect(find.text('Kontrol açık'), findsOneWidget);
  });

  for (final size in const [Size(1400, 1000), Size(412, 915)]) {
    testWidgets('overview and charts render without layout errors at $size', (t) async {
      t.view.physicalSize = size;
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      final ms = MotorScope()..ingest(livePayload(1, 300));
      ms.connected = true;
      await t.pumpWidget(host(OverviewScreen(ms: ms, goTo: (_) {})));
      expect(t.takeException(), isNull);
      expect(find.text('Motor akımı'), findsWidgets);
      await t.pumpWidget(host(ChartsScreen(ms: ms)));
      expect(t.takeException(), isNull);
    });
  }
}
