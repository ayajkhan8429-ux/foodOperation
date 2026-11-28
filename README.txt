FOOD RESCUE OPERATION
=====================

The app has three account roles with separate menus and dashboards:

1. Donor: signs up or logs in as Donor, posts food from the Donor Portal, and
   sees only the donations linked to that account. The Donor Dashboard shows
   donation status, receiving organization, receipt confirmation and
   distribution status. Sign up and login open this dashboard. It refreshes
   automatically. Each donation also has a
   private status link for checking only that donation.
2. NGO: signs up or logs in as NGO. It can use the Receiver Portal, NGO Record
   Portal and Live Dashboard. Sign up and login open the live dashboard. It can browse alerts, record receipt, confirm
   receipt and update distribution progress.
3. Volunteer: same receiver and tracking access as an NGO account. Donors do not
   see receiver or NGO portal links; NGOs and volunteers do not see the Donor
   Portal link.

The Live Dashboard for NGO/Volunteer accounts displays donor information,
receiver information, receiving organization and role level, receipt
confirmation, collector assignment and overall donation status. It polls for
changes every 10 seconds. Donation Tracking has a Collector column; only the
assigned NGO/Volunteer account can update that donation's collection status.
Distribution Tracking is a separate table with Food received, Distribution in
progress and Distributed choices. The receiving account can update its own
distribution records.

The homepage activity count is role-specific: Donors see their total donations;
NGO/Volunteer accounts see the number of distinct donations they confirmed
receiving. Signed-out visitors see the global completed-donation count.

Accounts are stored in the SQLite portal_accounts table. Passwords use Werkzeug
password hashes, never plain text. Donor donations are linked to donor accounts.
NGO records link to the receiving account and source donation. A receiver must
press Confirm Received before the donation is marked Collected and the donor's
status page shows confirmation.

Account pages:
- Sign up: /signup (Donor, NGO or Volunteer)
- Log in: /login
- Log out: available in the signed-in navigation

The homepage includes a bundled food illustration (static/food-rescue-hero.svg)
with a CSS contrast overlay so hero text remains readable. The image is local and
does not need an external image service or network access.

Setup
-----
1. Extract the ZIP and open the FoodRescue_Updated folder in a terminal.
2. Install dependencies: python -m pip install -r requirements.txt
3. Set a unique SECRET_KEY environment variable for session security.
4. Start the app: python app.py
5. Open http://127.0.0.1:5000

Receiver alerts poll every 10 seconds while their page is open. They do not send
SMS, WhatsApp, email or push notifications. Handle and distribute food safely.
