// MotorScope API client and live state (polling, 2 Hz).
//
// The server (App/Server) owns the board.  No accounts: monitoring is open, motor control needs the PIN, and
// stop / emergency stop never need it.  While a control token is held, every poll is also the motor keep-alive:
// if this app stops polling (closed, backgrounded, network lost) the server stops the motor within a few seconds.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

double? _d(Object? v) => v == null ? null : (v as num).toDouble();

class Sensors {
  final double? currentMa, voltageV, motorC, ambientC, humidity, pressureHpa, vibration, rpmEst;
  const Sensors({
    this.currentMa,
    this.voltageV,
    this.motorC,
    this.ambientC,
    this.humidity,
    this.pressureHpa,
    this.vibration,
    this.rpmEst,
  });

  factory Sensors.fromJson(Map<String, dynamic> j) => Sensors(
    currentMa: _d(j['current_ma']),
    voltageV: _d(j['voltage_v']),
    motorC: _d(j['motor_c']),
    ambientC: _d(j['ambient_c']),
    humidity: _d(j['humidity']),
    pressureHpa: _d(j['pressure_hpa']),
    vibration: _d(j['vibration']),
    rpmEst: _d(j['rpm_est']),
  );
}

class Motor {
  final String state, stateTr;
  final int duty;
  final bool monitored, calibrated;
  final String? calibration, scenario, scenarioName;
  const Motor({
    this.scenario,
    this.scenarioName,
    this.state = 'connecting',
    this.stateTr = 'BAĞLANIYOR',
    this.duty = 0,
    this.monitored = false,
    this.calibrated = false,
    this.calibration,
  });

  factory Motor.fromJson(Map<String, dynamic> j) => Motor(
    state: j['state'] ?? 'connecting',
    stateTr: j['state_tr'] ?? '',
    duty: ((j['duty'] ?? 0) as num).round(),
    monitored: j['monitored'] == true,
    calibrated: j['calibrated'] == true,
    calibration: j['calibration'] as String?,
    scenario: j['scenario'] as String?,
    scenarioName: j['scenario_name'] as String?,
  );

  bool get running => duty > 0;
}

class Finding {
  final String code, name, text;
  const Finding(this.code, this.name, this.text);
}

class LivePacket {
  final int seq, t;
  final String status, statusTr;
  final Motor motor;
  final Sensors sensors;
  final List<Finding> labels, hints, suspect, quality;
  final Map<String, String> reasons;
  final double? aiPct;
  final bool aiPartial;
  final List<String> aiTop;
  final String? message;

  const LivePacket({
    this.seq = 0,
    this.t = 0,
    this.status = 'idle',
    this.statusTr = 'BAĞLANTI YOK',
    this.motor = const Motor(),
    this.sensors = const Sensors(),
    this.labels = const [],
    this.hints = const [],
    this.suspect = const [],
    this.quality = const [],
    this.reasons = const {},
    this.aiPct,
    this.aiPartial = false,
    this.aiTop = const [],
    this.message,
  });

  factory LivePacket.fromJson(Map<String, dynamic> j) {
    List<Finding> list(String key) => [
      for (final e in (j[key] as List? ?? const [])) Finding(e['code'] ?? '', e['name'] ?? '', e['text'] ?? ''),
    ];
    final ai = j['ai'] as Map<String, dynamic>?;
    return LivePacket(
      seq: j['seq'] ?? 0,
      t: j['t'] ?? 0,
      status: j['status'] ?? 'idle',
      statusTr: j['status_tr'] ?? '',
      motor: Motor.fromJson((j['motor'] as Map).cast<String, dynamic>()),
      sensors: Sensors.fromJson((j['sensors'] as Map? ?? const {}).cast<String, dynamic>()),
      labels: list('labels'),
      hints: list('hints'),
      suspect: list('suspect'),
      quality: list('quality'),
      reasons: {for (final r in (j['reasons'] as List? ?? const [])) r['code'] as String: r['text'] as String},
      aiPct: ai == null ? null : _d(ai['pct']),
      aiPartial: ai?['partial'] == true,
      aiTop: [for (final s in (ai?['top'] as List? ?? const [])) s as String],
      message: j['message'] as String?,
    );
  }
}

class Point {
  final int seq, t, duty;
  final String status;
  final double? ai, currentMa, voltageV, motorC, ambientC, humidity, vibration, rpmEst;
  Point(Map<String, dynamic> j)
    : seq = j['seq'],
      t = j['t'],
      duty = ((j['duty'] ?? 0) as num).round(),
      status = j['status'] ?? 'idle',
      ai = _d(j['ai']),
      currentMa = _d(j['current_ma']),
      voltageV = _d(j['voltage_v']),
      motorC = _d(j['motor_c']),
      ambientC = _d(j['ambient_c']),
      humidity = _d(j['humidity']),
      vibration = _d(j['vibration']),
      rpmEst = _d(j['rpm_est']);
}

class Alarm {
  final int id, start;
  final int? end;
  final List<String> names;
  final String? reason;
  final int? duty;
  final double? maxAi;
  final bool active;
  Alarm(Map<String, dynamic> j)
    : id = j['id'],
      start = j['start'],
      end = j['end'],
      names = [for (final n in j['names'] as List) n as String],
      reason = j['reason'],
      duty = (j['duty'] as num?)?.round(),
      maxAi = _d(j['max_ai']),
      active = j['active'] == true;
}

class Scenario {
  final String id, cls, name;
  final List<int> duties;
  Scenario(Map<String, dynamic> j)
    : id = j['id'],
      cls = j['cls'] ?? '',
      name = j['name'] ?? j['id'],
      duties = [for (final d in (j['duties'] as List? ?? const [])) (d as num).round()];
}

class CommandResult {
  final bool ok;
  final String message;
  const CommandResult(this.ok, this.message);
}

/// Live state of one server.  Polls /api/live every 500 ms and /api/alarms every 3 s.
class MotorScope extends ChangeNotifier {
  static const maxPoints = 1200; // 10 min at 2 Hz
  static const _prefKey = 'server_url';
  // Web: the page is served by the server itself and a quick tunnel gets a new address on every start, so an address
  // saved under an earlier (dead) tunnel must not override the page's own origin: saved addresses are per origin.
  static String get _key => kIsWeb ? '$_prefKey@${Uri.base.origin}' : _prefKey;

  String server = '';
  String? token;
  LivePacket live = const LivePacket();
  final List<Point> points = [];
  List<Alarm> alarms = const [];
  bool connected = false;
  String mode = '';
  List<Scenario> scenarios = const [];
  String? error;
  int _since = 0;
  String? _run;
  int _lastAlarmId = 0;
  Timer? _timer, _alarmTimer, _infoRetry;
  bool _busy = false;
  bool _disposed = false;
  int _gen = 0; // bumped on every server change: late answers from the previous server are dropped
  final _newAlarm = StreamController<Alarm>.broadcast();
  final http.Client _http;
  final bool _ownsClient;

  MotorScope({http.Client? client}) : _http = client ?? http.Client(), _ownsClient = client == null;

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  Stream<Alarm> get newAlarms => _newAlarm.stream;
  bool get hasControl => token != null;

  /// Web build served by the server: same origin.  Android: the saved address (tunnel or LAN).
  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_key);
    if (saved != null && saved.isNotEmpty) {
      server = saved;
    } else if (kIsWeb) {
      server = Uri.base.origin;
    }
    if (server.isNotEmpty) start();
  }

  static String normalize(String url) {
    var u = url.trim();
    if (u.isEmpty) return u;
    if (!u.startsWith('http://') && !u.startsWith('https://')) u = 'https://$u';
    while (u.endsWith('/')) {
      u = u.substring(0, u.length - 1);
    }
    return u;
  }

  Future<String?> testServer(String url) async {
    try {
      final r = await _http.get(Uri.parse('${normalize(url)}/api/info')).timeout(const Duration(seconds: 6));
      if (r.statusCode != 200) return 'sunucu cevabı ${r.statusCode}';
      final j = jsonDecode(utf8.decode(r.bodyBytes));
      return j['name'] == 'MotorScope' ? null : 'bu bir MotorScope sunucusu değil';
    } catch (e) {
      return 'bağlanılamadı: $e';
    }
  }

  Future<void> setServer(String url) async {
    server = normalize(url);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_key, server);
    _gen++;
    _busy = false;
    token = null;
    points.clear();
    alarms = const [];
    _since = 0;
    _run = null;
    _lastAlarmId = 0;
    connected = false;
    start();
    _notify();
  }

  void start() {
    _timer?.cancel();
    _alarmTimer?.cancel();
    _infoRetry?.cancel();
    _timer = Timer.periodic(const Duration(milliseconds: 500), (_) => poll());
    _alarmTimer = Timer.periodic(const Duration(seconds: 3), (_) => pollAlarms());
    poll();
    pollAlarms();
    loadInfo();
  }

  /// Server mode ("device" = real board, "replay" = virtual motor) and its scenarios.
  Future<void> loadInfo() async {
    final gen = _gen;
    void retry() {
      _infoRetry?.cancel();
      if (!_disposed && gen == _gen) _infoRetry = Timer(const Duration(seconds: 5), loadInfo);
    }

    try {
      final r = await _http.get(_u('/api/info')).timeout(const Duration(seconds: 6));
      if (_disposed || gen != _gen) return;
      if (r.statusCode != 200) return retry();
      final j = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
      mode = j['mode'] ?? '';
      scenarios = [for (final x in (j['scenarios'] as List? ?? const [])) Scenario((x as Map).cast<String, dynamic>())];
      if (mode == 'replay' && scenarios.isEmpty) retry(); // still preparing the recordings
      _notify();
    } catch (_) {
      retry();
    }
  }

  bool get virtual => mode == 'replay';

  void stopPolling() {
    _timer?.cancel();
    _alarmTimer?.cancel();
  }

  Uri _u(String path, [Map<String, String>? q]) => Uri.parse('$server$path').replace(queryParameters: q);

  Future<void> poll() async {
    if (_busy || server.isEmpty || _disposed) return;
    _busy = true;
    final gen = _gen;
    final sent = token;
    try {
      final q = {'since': '$_since', 'token': ?sent};
      final r = await _http.get(_u('/api/live', q)).timeout(const Duration(seconds: 4));
      if (gen != _gen) return;
      if (r.statusCode != 200) throw Exception('HTTP ${r.statusCode}');
      ingest(jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>, sentToken: sent, fromPoll: true);
      connected = true;
      error = null;
    } catch (e) {
      if (gen != _gen) return;
      connected = false;
      error = '$e';
    } finally {
      if (gen == _gen) {
        _busy = false;
        _notify();
      }
    }
  }

  @visibleForTesting
  void ingest(Map<String, dynamic> j, {String? sentToken, bool fromPoll = false}) {
    live = LivePacket.fromJson((j['current'] as Map).cast<String, dynamic>());
    var pts = [for (final p in j['points'] as List) Point((p as Map).cast<String, dynamic>())];
    final run = j['run'] as String?;
    final newRun = run != null && _run != null && run != _run;
    if (run != null) _run = run;
    if (live.seq < _since || newRun) {
      // server restarted: its sequence (and its alarm ids) start again.  The run id also catches a restarted server
      // whose sequence already grew past ours (app in the background meanwhile); its points of this answer were
      // filtered by our old cursor, so they are dropped and the next poll fetches the whole buffer.
      points.clear();
      _lastAlarmId = 0;
      alarms = const [];
      if (newRun) pts = const [];
    }
    final lastSeq = points.isEmpty ? 0 : points.last.seq;
    points.addAll(pts.where((p) => p.seq > lastSeq));
    if (points.length > maxPoints) points.removeRange(0, points.length - maxPoints);
    _since = points.isEmpty ? 0 : points.last.seq;
    // expired / server restarted -- but only for the token this answer was about (a login may have happened
    // while the poll was on its way)
    final about = fromPoll ? sentToken : token;
    if (token != null && about == token && j['control'] == false) token = null;
  }

  Future<void> pollAlarms() async {
    if (server.isEmpty || _disposed) return;
    final gen = _gen;
    try {
      final r = await _http.get(_u('/api/alarms')).timeout(const Duration(seconds: 4));
      if (r.statusCode != 200 || gen != _gen || _disposed) return;
      final j = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
      alarms = [for (final a in j['alarms'] as List) Alarm((a as Map).cast<String, dynamic>())];
      if (alarms.isNotEmpty && alarms.first.id > _lastAlarmId) {
        if (_lastAlarmId != 0 || alarms.first.active) _newAlarm.add(alarms.first);
        _lastAlarmId = alarms.first.id;
      }
      _notify();
    } catch (_) {}
  }

  Future<String?> login(String pin) async {
    final gen = _gen;
    try {
      final r = await _http
          .post(_u('/api/login'), headers: {'content-type': 'application/json'}, body: jsonEncode({'pin': pin}))
          .timeout(const Duration(seconds: 6));
      final j = jsonDecode(utf8.decode(r.bodyBytes));
      if (gen != _gen) return 'sunucu değişti: tekrar deneyin';
      if (r.statusCode != 200) return (j['detail'] ?? 'giriş başarısız').toString();
      token = j['token'];
      _notify();
      return null;
    } catch (e) {
      return 'bağlanılamadı: $e';
    }
  }

  void lock() {
    token = null;
    _notify();
  }

  Future<CommandResult> command(String action, {int? duty, String? scenario, int? calSeconds}) async {
    final sent = token;
    try {
      final r = await _http
          .post(
            _u('/api/control'),
            headers: {'content-type': 'application/json'},
            body: jsonEncode({
              'token': sent ?? '',
              'action': action,
              'duty': ?duty,
              'scenario': ?scenario,
              'cal_seconds': ?calSeconds,
            }),
          )
          .timeout(const Duration(seconds: 6));
      final j = jsonDecode(utf8.decode(r.bodyBytes));
      if (r.statusCode == 401 && token == sent) {
        token = null;
        _notify();
      }
      poll();
      return CommandResult(r.statusCode == 200 && j['ok'] == true, (j['message'] ?? j['detail'] ?? '').toString());
    } catch (e) {
      return CommandResult(false, 'bağlanılamadı: $e');
    }
  }

  /// No PIN needed.  Retried a few times: this is the safety path.
  Future<CommandResult> emergencyStop() async {
    for (var i = 0; i < 3; i++) {
      try {
        final r = await _http.post(_u('/api/estop')).timeout(const Duration(seconds: 3));
        if (r.statusCode == 200) {
          poll();
          return const CommandResult(true, 'ACİL DURDURMA gönderildi');
        }
      } catch (_) {}
    }
    return const CommandResult(
      false,
      'ACİL DURDURMA gönderilemedi: bağlantı yok (motor, uygulama bağlantısı koptuğunda en geç '
      '15 s içinde kendiliğinden durur; sunucu/PC çökerse kart 0,5 s içinde durdurur)',
    );
  }

  @override
  void dispose() {
    _disposed = true;
    stopPolling();
    _infoRetry?.cancel();
    _newAlarm.close();
    if (_ownsClient) _http.close();
    super.dispose();
  }
}
