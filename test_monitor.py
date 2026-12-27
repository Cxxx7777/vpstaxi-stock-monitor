import unittest
from pathlib import Path

import monitor

SAMPLE_HTML_OUT = """
<ul class="vt-plans" role="list" data-count="4">
  <li class="vt-plan">
    <div class="vt-plan-head">
      <h2>LA 4G</h2>
      <span class="vt-stock vt-stock-low">1 left</span>
    </div>
    <p class="vt-plan-price"><strong>$20.00</strong>/mo</p>
    <div class="vt-plan-go">
      <a rel="nofollow" data-vt-plan href="/order/config/index/vps/?group_id=4&amp;pricing_id=16">Select</a>
    </div>
  </li>
  <li class="vt-plan is-out">
    <div class="vt-plan-head">
      <h2>LA 512M</h2>
      <span class="vt-stock vt-stock-out">Sold out</span>
    </div>
    <p class="vt-plan-price"><strong>$3.00</strong>/mo</p>
    <div class="vt-plan-go"><p>Sold out</p></div>
  </li>
  <li class="vt-plan is-out">
    <div class="vt-plan-head">
      <h2>LA 1G</h2>
      <span class="vt-stock vt-stock-out">Sold out</span>
    </div>
    <p class="vt-plan-price"><strong>$5.00</strong>/mo</p>
    <div class="vt-plan-go"><p>Sold out</p></div>
  </li>
</ul>
"""

SAMPLE_HTML_RESTOCKED = SAMPLE_HTML_OUT.replace(
    """  <li class="vt-plan is-out">
    <div class="vt-plan-head">
      <h2>LA 512M</h2>
      <span class="vt-stock vt-stock-out">Sold out</span>
    </div>
    <p class="vt-plan-price"><strong>$3.00</strong>/mo</p>
    <div class="vt-plan-go"><p>Sold out</p></div>
  </li>""",
    """  <li class="vt-plan">
    <div class="vt-plan-head">
      <h2>LA 512M</h2>
      <span class="vt-stock vt-stock-low">3 left</span>
    </div>
    <p class="vt-plan-price"><strong>$3.00</strong>/mo</p>
    <div class="vt-plan-go">
      <a rel="nofollow" data-vt-plan href="/order/config/index/vps/?group_id=4&amp;pricing_id=12">Select</a>
    </div>
  </li>""",
)


class MonitorTests(unittest.TestCase):
    def test_parse_out_of_stock(self) -> None:
        plans = monitor.parse_plans(SAMPLE_HTML_OUT)
        by_name = {p.name: p for p in plans}
        self.assertTrue(by_name["LA 4G"].in_stock)
        self.assertEqual(
            by_name["LA 4G"].order_url,
            "https://my.vps.taxi/order/config/index/vps/?group_id=4&pricing_id=16",
        )
        self.assertFalse(by_name["LA 512M"].in_stock)
        self.assertEqual(by_name["LA 512M"].price, "$3.00/mo")
        self.assertFalse(by_name["LA 1G"].in_stock)
        self.assertEqual(by_name["LA 1G"].price, "$5.00/mo")

    def test_restock_deduplication_and_renotify(self) -> None:
        plans_out = monitor.parse_plans(SAMPLE_HTML_OUT)
        plans_in = monitor.parse_plans(SAMPLE_HTML_RESTOCKED)

        # Initial run: both sold out -> no notification
        restocked, state, changed = monitor.detect_restocked(plans_out, ["LA 512M", "LA 1G"], {})
        self.assertEqual(restocked, [])
        self.assertTrue(changed)

        # LA 512M restocks -> notify once
        restocked, state, changed = monitor.detect_restocked(plans_in, ["LA 512M", "LA 1G"], state)
        self.assertEqual([p.name for p in restocked], ["LA 512M"])
        self.assertTrue(changed)

        # Still in stock on next poll -> do NOT spam again
        restocked, state, changed = monitor.detect_restocked(plans_in, ["LA 512M", "LA 1G"], state)
        self.assertEqual(restocked, [])
        self.assertFalse(changed)

        # Sells out again -> state updated, no email
        restocked, state, changed = monitor.detect_restocked(plans_out, ["LA 512M", "LA 1G"], state)
        self.assertEqual(restocked, [])
        self.assertTrue(changed)

        # Restocks a second time -> notify again
        restocked, state, changed = monitor.detect_restocked(plans_in, ["LA 512M", "LA 1G"], state)
        self.assertEqual([p.name for p in restocked], ["LA 512M"])
        self.assertTrue(changed)

    def test_email_message_contains_direct_order_link(self) -> None:
        plans_in = monitor.parse_plans(SAMPLE_HTML_RESTOCKED)
        la_512m = [p for p in plans_in if p.name == "LA 512M"]
        msg = monitor.build_email_message(
            "cwx777777@outlook.com",
            "sender@example.com",
            la_512m,
            monitor.DEFAULT_URL,
        )
        self.assertIn("LA 512M", msg["Subject"])
        body = msg.get_content()
        self.assertIn("https://my.vps.taxi/order/config/index/vps/?group_id=4&pricing_id=12", body)
        self.assertIn("3 left", body)


if __name__ == "__main__":
    unittest.main()
