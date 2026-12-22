import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import patch

import test_recovery as recovery
from test_oai import record, response
import arxiv_daily_digest_simple as d


FRI = datetime(2026, 9, 11, 7, tzinfo=timezone.utc)
SAT = FRI + timedelta(days=1)
MON = FRI + timedelta(days=3)


def channel(now=FRI, papers=('2609.00001v2',), category='physics.optics'):
    stamp = format_datetime(now.astimezone(d.EASTERN).replace(hour=0))
    items = ''.join(f'''<item><title>Integrated lithium niobate</title>
        <link>https://arxiv.org/abs/{pid.rsplit("v", 1)[0]}</link>
        <guid isPermaLink="false">oai:arXiv.org:{pid}</guid>
        <description>arXiv:{pid} Announce Type: replace Abstract: Photonics</description>
        <pubDate>{stamp}</pubDate><category>{category}</category></item>''' for pid in papers)
    return f'''<rss version="2.0"><channel><title>{category}</title>
        <link>https://arxiv.org/list/{category}/new</link><description>Announcements</description>
        <pubDate>{stamp}</pubDate><lastBuildDate>{stamp}</lastBuildDate>
        {items}</channel></rss>'''.encode()


class RSSTests(unittest.TestCase):
    client = recovery.RecoveryTests.client
    args = recovery.RecoveryTests.args

    def setUp(self):
        recovery.RecoveryTests.setUp(self)
        d.SOURCE = 'rss'
        self.enterContext(patch.object(d, 'CATEGORIES', ['physics.optics']))
        self.enterContext(patch.object(d, 'KEYWORD_GROUPS', {'G': ['lithium niobate']}))
        self.enterContext(patch.object(d, 'validate_email_config'))
        self.enterContext(patch.dict(d.os.environ, {'GITHUB_STEP_SUMMARY': ''}))
        self.send = self.enterContext(patch.object(d, 'send_email'))
        self.addCleanup(setattr, d, '_CLIENT', d._CLIENT)

    def prior(self, now):
        state = d.load_state()
        state.update(last_rss_day=now.date().isoformat(), last_complete_at=now.isoformat(),
                     last_complete_day=now.date().isoformat())
        d.atomic_json(d.STATE_PATH, state)

    def simulate(self, now, payloads, result=0, **kw):
        client, urls, _ = self.client(payloads)
        client.now = lambda: now
        def factory(state):
            client.state = state
            return client
        with patch.object(d, 'utc_now', return_value=now), patch.object(d, 'Client', factory):
            self.assertEqual(d.run(self.args(scheduled=True, **kw)), result)
        return urls

    def test_canonical_ids_links_and_time_labels(self):
        self.prior(FRI - timedelta(days=1))
        urls = self.simulate(FRI, [channel(papers=['2612.27805v1', 'quant-ph/9901001v3'])])
        self.assertEqual(urls, ['https://rss.arxiv.org/rss/physics.optics'])
        body = self.send.call_args.args[1]
        self.assertIn('https://arxiv.org/abs/2612.27805', body)
        self.assertIn('https://arxiv.org/abs/quant-ph/9901001', body)
        self.assertIn('当前 v3', body)
        self.assertNotIn('oai:', body)
        self.assertIn('公告时间', body)
        self.assertNotIn('首次提交', body)

    def test_description_carries_version(self):
        feed = d.validate_rss(channel().replace(b'00001v2</guid>', b'00001</guid>'))
        self.assertEqual(feed.entries[0].id, '2609.00001v2')

    def test_bad_channel_or_conflicting_ids(self):
        for data in (b'<html/>', b'<rss><channel/></rss>',
                     channel().replace(b'00001v2</guid>', b'00002v2</guid>')):
            with self.assertRaises(d.InvalidFeed):
                d.validate_rss(data)

    def test_weekend_is_one_request(self):
        self.prior(FRI)
        self.assertEqual(len(self.simulate(SAT, [channel(SAT, [])])), 1)
        self.assertIn('0 Papers', self.send.call_args.args[0])
        self.assertEqual(self.simulate(SAT + timedelta(hours=4), []), [])
        self.send.assert_called_once()

    def test_empty_weekday_verified_once(self):
        self.prior(MON - timedelta(days=1))
        urls = self.simulate(MON, [channel(MON, []), response(error='noRecordsMatch')])
        self.assertEqual(len(urls), 2)
        self.assertIn('oaipmh.arxiv.org', urls[1])

    def test_stale_weekend_does_not_count_as_monday(self):
        self.simulate(MON, [channel(SAT, [])], 2)
        self.send.assert_not_called()
        self.assertIsNone(d.load_state()['last_complete_at'])

    def test_403_no_host_switch(self):
        self.assertEqual(len(self.simulate(FRI, [recovery.http_error(403)], 2)), 1)
        self.assertEqual(self.simulate(FRI + timedelta(minutes=5), []), [])
        self.send.assert_not_called()

    def test_429_persists_across_runs(self):
        self.simulate(FRI, [recovery.http_error(429, 7200)], 2)
        self.assertEqual(self.simulate(FRI + timedelta(minutes=90), []), [])
        self.assertEqual(d.load_state()['not_before'], (FRI + timedelta(hours=2)).isoformat())
        self.send.assert_not_called()

    def test_more_than_100_and_resume_after_throttle(self):
        self.prior(FRI)
        rows = ''.join(record(id=f'2609.{i:05d}') for i in range(1, 101))
        urls = self.simulate(MON, [channel(MON), response(rows, 'p2'),
                                   recovery.http_error(429)], 2)
        self.assertIn('from=2026-09-09', urls[1])
        self.send.assert_not_called()
        urls = self.simulate(MON + timedelta(hours=2), [response(record(id='2609.00101'))])
        self.assertEqual(len(urls), 1)
        self.assertIn('resumptionToken=p2', urls[0])
        self.assertIn('101 Papers', self.send.call_args.args[0])
        self.assertIn('当前 v2', self.send.call_args.args[1])

    def test_migration_keeps_pending_window_and_preview_never_sends(self):
        state = d.load_state()
        d.begin_cycle(state, FRI, 7)
        state['pending'].update(config_hash='old', batches={'physics.optics': {'done': True}})
        d.atomic_json(d.STATE_PATH, state)
        urls = self.simulate(MON, [channel(MON), response()], dry_run=True)
        self.assertIn('from=2026-09-04', urls[1])
        self.assertIsNone(d.load_state()['last_complete_at'])
        self.send.assert_not_called()
        self.assertEqual(self.simulate(MON, []), [])
        self.send.assert_called_once()

    def test_cross_day_refresh_includes_previously_complete_categories(self):
        self.prior(FRI - timedelta(days=1))
        with patch.object(d, 'CATEGORIES', ['physics.optics', 'quant-ph']):
            self.simulate(FRI, [channel(), recovery.http_error(403)], 2)
            urls = self.simulate(SAT, [channel(SAT, []), channel(SAT, [], 'quant-ph'),
                                       response(error='noRecordsMatch')])
        self.assertEqual(len(urls), 3)
        self.assertIn('/rss/physics.optics', urls[0])
        self.assertIn('1 Papers', self.send.call_args.args[0])
        self.assertEqual(d.load_state()['last_complete_day'], '2026-09-12')

    def test_diagnose_uses_rss(self):
        urls = self.simulate(FRI, [channel()], diagnose=True)
        self.assertEqual(urls, [d.build_rss_url('physics.optics')])
        self.send.assert_not_called()
        self.assertIsNone(d.load_state()['pending'])
