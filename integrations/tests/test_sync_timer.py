from unittest import mock

from django.test import SimpleTestCase, override_settings

from integrations import release_sync


class TimerTests(SimpleTestCase):
    def test_off(self):
        with mock.patch.object(release_sync.threading, "Thread") as thread:
            with override_settings(AUTO_SYNC_MINUTES=0):
                self.assertFalse(release_sync.start_timer())
            with override_settings(AUTO_SYNC_MINUTES=60, RELEASE_BRANCH_SYNC=False):
                self.assertFalse(release_sync.start_timer())
            thread.assert_not_called()

    @override_settings(AUTO_SYNC_MINUTES=60, RELEASE_BRANCH_SYNC=True)
    def test_goes_on_after_a_failed_round(self):
        class Stop(BaseException):
            pass
        with mock.patch.object(release_sync.threading, "Thread") as thread:
            self.assertTrue(release_sync.start_timer())
        rounds = thread.call_args.kwargs["target"]
        with mock.patch.object(release_sync, "sync_all", side_effect=[OSError("database away"), None]) as sync, \
                mock.patch.object(release_sync, "connections"), self.assertLogs(release_sync.log, "ERROR"), \
                mock.patch.object(release_sync.time, "sleep", side_effect=[None, None, Stop]) as sleep:
            self.assertRaises(Stop, rounds)
        self.assertEqual((sync.call_count, [c.args[0] for c in sleep.call_args_list]), (2, [60, 3600, 3600]))

    def test_every_product_is_synced(self):
        with mock.patch.object(release_sync.repos, "any_configured", return_value=True), \
                mock.patch.object(release_sync, "Product") as product, mock.patch.object(release_sync, "_run") as run:
            product.objects.order_by().values_list.return_value = [1, 3]
            release_sync.sync_all()
        self.assertEqual([c.args[0] for c in run.call_args_list], [1, 3])
