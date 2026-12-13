@TestOn('browser')
library;

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:motorscope_app/api.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test('web: an address saved under an earlier tunnel does not override the page origin', () async {
    // what the previous app version saved (global key) and what another origin saved
    SharedPreferences.setMockInitialValues({
      'server_url': 'https://old-dead.trycloudflare.com',
      'server_url@https://other.trycloudflare.com': 'https://other.trycloudflare.com',
    });
    final asked = <String>[];
    final ms = MotorScope(client: MockClient((r) async {
      asked.add(r.url.origin);
      return http.Response(jsonEncode({'name': 'MotorScope', 'alarms': []}), 404);
    }));
    await ms.init();
    expect(ms.server, Uri.base.origin);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(asked.every((o) => o == Uri.base.origin), isTrue, reason: '$asked');
    // a deliberate choice on this origin is kept for this origin
    await ms.setServer('https://lan-pc.example:8800');
    final again = MotorScope(client: MockClient((r) async => http.Response('{}', 404)));
    await again.init();
    expect(again.server, 'https://lan-pc.example:8800');
    ms.dispose();
    again.dispose();
  });
}
