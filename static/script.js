document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-confirm]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!confirm(button.dataset.confirm)) event.preventDefault();
    });
  });
  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", () => {
      const submit = form.querySelector('button[type="submit"]');
      if (submit && !submit.dataset.confirm) {
        submit.disabled = true;
        submit.textContent = "Submitting...";
      }
    });
  });
});

// Receiver portal: poll for newly posted donations and notify on-page.
if (window.RECEIVER_LIVE) {
  let knownIds = new Set(Array.from(document.querySelectorAll('.listing article.card')).map(card => card.dataset.donationId).filter(Boolean));
  // Use visible donation cards' ids from their request form actions as baseline.
  document.querySelectorAll('form.request').forEach(form => { const m=form.action.match(/contact-donor\/(\d+)/); if(m) knownIds.add(m[1]); });
  async function pollReceiverAlerts() {
    try {
      const response = await fetch('/api/receiver-alerts');
      if (!response.ok) return;
      const donations = await response.json();
      const fresh = donations.filter(d => !knownIds.has(String(d.id)));
      if (fresh.length) {
        fresh.forEach(d => knownIds.add(String(d.id)));
        const box = document.getElementById('new-alert');
        if (box) { box.style.display='block'; box.innerHTML = '🔔 <b>New food donation!</b> ' + fresh.map(d => `${d.food_name} — ${d.quantity}, pickup: ${d.pickup_location}`).join('<br>') + ' <a href="/available">View and request pickup</a>'; }
        // Update the listing so new cards appear on the receiver's page.
        setTimeout(() => location.reload(), 1200);
      }
    } catch (err) { /* keep the demo page usable if polling is temporarily unavailable */ }
  }
  setInterval(pollReceiverAlerts, 10000);
}

// NGO/volunteer dashboard: refresh the tracking view when receipt or status changes.
if (window.DASHBOARD_LIVE) {
  const dashboardSnapshot = JSON.stringify(window.DASHBOARD_SNAPSHOT || []);
  async function pollDashboardTracking() {
    try {
      const response = await fetch('/api/dashboard-tracking');
      if (!response.ok) return;
      const current = JSON.stringify(await response.json());
      if (current !== dashboardSnapshot) {
        location.reload();
        return;
      }
      const label = document.getElementById('dashboard-live-status');
      if (label) label.textContent = 'Live tracking is on · checked just now.';
    } catch (err) { /* keep the dashboard usable while polling is unavailable */ }
  }
  setInterval(pollDashboardTracking, 10000);
}

// Donor dashboard: refresh only the signed-in donor's own status list.
if (window.DONOR_DASHBOARD_LIVE) {
  setInterval(() => location.reload(), 15000);
}
