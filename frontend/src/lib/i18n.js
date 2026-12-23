const D = {
  farmer: ['Farmer', 'किसान'], operator: ['Operator & Audit', 'ऑपरेटर और ऑडिट'], verifier: ['Hash Verifier', 'हैश जाँच'],
  online: ['ONLINE', 'चालू'], offline: ['OFFLINE', 'बंद'], unknown: ['UNKNOWN', 'अज्ञात'], liveFeed: ['Live feed', 'लाइव फ़ीड'],
  waking: ['Waking Render backend…', 'Render सर्वर चालू हो रहा है…'], sim: ['Simulated Wokwi hardware. Test or mock payments only.', 'Wokwi सिम्युलेटेड हार्डवेयर। केवल टेस्ट या मॉक भुगतान।'],
  safe: ['Your produce is safe', 'आपकी उपज सुरक्षित है'], nodata: ['Waiting for sensor data', 'सेंसर डेटा की प्रतीक्षा'],
  watching: ['Breach detected — checking duration', 'सीमा उल्लंघन — अवधि जाँची जा रही है'], sent: ['Cooling breach — Refund sent', 'कूलिंग में गड़बड़ी — रिफ़ंड भेजा गया'],
  due: ['Cooling breach — Refund in progress', 'कूलिंग में गड़बड़ी — रिफ़ंड प्रक्रिया में'], door: ['Door fault recorded — No refund', 'दरवाज़े की गलती दर्ज — रिफ़ंड नहीं'],
  book: ['Book crate space', 'क्रेट की जगह बुक करें'], name: ['Farmer name', 'किसान का नाम'], crates: ['Crates', 'क्रेट'], hours: ['Hours', 'घंटे'],
  create: ['Create booking', 'बुकिंग बनाएँ'], payMock: ['Pay Escrow (Mock Mode)', 'भुगतान करें (मॉक मोड)'], pay: ['Pay with Razorpay (Test)', 'Razorpay से भुगतान (टेस्ट)'],
  booking: ['Booking', 'बुकिंग'], otp: ['Your OTP (valid 10 minutes)', 'आपका OTP (10 मिनट तक मान्य)'], newOtp: ['Get new code', 'नया कोड लें'],
  enter: ['Enter OTP', 'OTP डालें'], unlock: ['Unlock Door', 'दरवाज़ा खोलें'], waiting: ['Waiting for chamber relay ACK…', 'चैम्बर रिले की पुष्टि की प्रतीक्षा…'],
  opened: ['Door Unlocked', 'दरवाज़ा खुल गया'], noack: ['Command sent, but the chamber has not confirmed', 'आदेश भेजा गया, पर चैम्बर से पुष्टि नहीं मिली'],
  paid: ['Paid', 'भुगतान'], refund: ['Refund', 'रिफ़ंड'], kept: ['Not refunded', 'रिफ़ंड नहीं हुआ'], reset: ['New booking', 'नई बुकिंग'],
  e0: ['Network timeout. Try again.', 'नेटवर्क समय समाप्त। दोबारा कोशिश करें।'], e401: ['Wrong OTP', 'गलत OTP'], e409: ['OTP already used or booking not active', 'OTP इस्तेमाल हो चुका है या बुकिंग सक्रिय नहीं'],
  e410: ['OTP expired', 'OTP की समय-सीमा समाप्त'], e423: ['Locked after too many wrong codes', 'बहुत गलत कोड के बाद लॉक'], e503: ['Chamber is offline', 'चैम्बर ऑफ़लाइन है'], eX: ['Request failed', 'अनुरोध विफल'],
  temp: ['Temp', 'तापमान'], hum: ['Humidity', 'नमी'], doorL: ['Door', 'दरवाज़ा'], mains: ['Mains', 'बिजली'], open: ['Open', 'खुला'], closed: ['Closed', 'बंद'], on: ['On', 'चालू'], off: ['Cut', 'कटी'],
  chart: ['Thermal log (8.0°C limit)', 'तापमान रिकॉर्ड (8.0°C सीमा)'], bookings: ['Bookings', 'बुकिंग सूची'], events: ['Fault events', 'गड़बड़ी की घटनाएँ'], empty: ['Nothing yet', 'अभी कुछ नहीं'],
  status: ['Status', 'स्थिति'], verdict: ['Verdict', 'निर्णय'], refundId: ['Refund ID', 'रिफ़ंड आईडी'],
  created: ['Created', 'बनाई गई'], active: ['Active', 'सक्रिय'], pending: ['Pending', 'लंबित'], processing: ['Processing', 'प्रक्रिया में'], processed: ['Processed', 'पूरा'], failed: ['Failed', 'विफल'],
  v_user: ['Farmer fault', 'किसान की गलती'], v_operator: ['Operator fault', 'ऑपरेटर की गलती'],
  epoch: ['Epoch (device boot)', 'एपॉक (डिवाइस सत्र)'], tamper: ['Simulate Tamper', 'छेड़छाड़ आज़माएँ'], restore: ['Reset to Live Ledger', 'असली रिकॉर्ड पर लौटें'], copy: ['Copy spec', 'सूत्र कॉपी करें'], print: ['Print certificate', 'प्रमाणपत्र प्रिंट करें'],
  cert: ['Evidence Certificate', 'साक्ष्य प्रमाणपत्र'], verified: ['VERIFIED', 'सत्यापित'], broken: ['MISMATCH', 'मेल नहीं'], edited: ['Includes local tamper edits', 'इसमें आज़माइशी बदलाव शामिल हैं'],
  partial: ['Verification starts at the first captured reading', 'जाँच पहली दर्ज रीडिंग से शुरू होती है'], gap: ['Unlinked gap', 'कड़ी टूटी'], count: ['Readings', 'रीडिंग'],
  expected: ['EXPECTED', 'अपेक्षित'], recomputed: ['RECOMPUTED', 'दोबारा गणना'], https: ['Verification needs HTTPS or localhost.', 'जाँच के लिए HTTPS या localhost ज़रूरी है।'],
  limit: ['Checks the SHA-256 chain only. Device signatures are checked by the server.', 'केवल SHA-256 कड़ी की जाँच। डिवाइस हस्ताक्षर सर्वर जाँचता है।'],
}
const REASONS = {
  'Mains power was cut during the breach': 'उल्लंघन के दौरान बिजली कटी',
  'Temperature rose above the SLA with door closed and power on: cooling failure': 'दरवाज़ा बंद और बिजली चालू होने पर तापमान बढ़ा: कूलिंग विफल',
  'Door was left open after the farmer\'s OTP unlock': 'किसान के OTP से खोलने के बाद दरवाज़ा खुला रहा',
  'Door was open with no farmer unlock: access control failed': 'बिना OTP के दरवाज़ा खुला: प्रवेश नियंत्रण विफल',
}
export const translator = (lang) => {
  const t = (key) => D[key]?.[lang === 'hi' ? 1 : 0] ?? key
  t.reason = (text) => (lang === 'hi' ? REASONS[text] ?? D.eX[1] : text)
  t.error = (status) => t(D['e' + status] ? 'e' + status : 'eX')
  t.locale = lang === 'hi' ? 'hi-IN' : 'en-IN'
  return t
}
export const rupees = (paise) => '₹' + (paise / 100).toFixed(2)
