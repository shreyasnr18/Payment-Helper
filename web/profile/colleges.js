// Full COMEDK Engineering Colleges list (extracted from uploaded PDF: E001 - E224)
const COMEDK_COLLEGES = [
  ["E001", "Acharya Institute of Technology- Soladevanahalli, Bengaluru"],
  ["E003", "Dr. ACS College of Engineering Kambipura -(Mysore Road), Bengaluru"],
  ["E004", "Adichunchanagiri Institute Of Technology-Jyothi Nagara, Chikkamagaluru"],
  ["E005", "Akash Institute of Engineering and Technology-Devanahalli, Bengaluru Rural"],
  ["E006", "Alva's Institute of Engineering & Technology-Moodbidri, Mangaluru"],
  ["E007", "AMC Engineering College-Bannerghatta Rd, Bengaluru"],
  ["E009", "Angadi Institute of Technology and Management-Savagaon Road, Belagavi"],
  ["E011", "APS College of Engineering-Kanakapura Road, Bengaluru"],
  ["E012", "Atria Institute of Technology-Hebbal, Bengaluru"],
  ["E013", "Akshaya Institute of Technology-Koratagere Road, Tumakuru"],
  ["E014", "Anuvartik Mirji Bharatesh Institute of Technology-Shindholli Cross, Belagavi"],
  ["E015", "B.N.M. Institute of Technology-Banashankari, Bengaluru"],
  ["E016", "KLE Technological University (Formerly known as BVBCET)-Vidyanagar, Hubballi"],
  ["E017", "Ballari Institute of Technology & Management-Near Allipura, Ballari"],
  ["E019", "Bangalore Institute of Technology-V V Puram, Bengaluru"],
  ["E020", "Bangalore Technological Institute-Chikkanayakanahalli Dinne, Bengaluru"],
  ["E021", "Bapuji Institute of Engineering & Technology- Shamanur Road, Davangere"],
  ["E023", "Basavakalyan Engineering College-NH9 Basavakalyan, Bidar"],
  ["E024", "Basaveshwar Engineering College-Vidyanagar, Bagalkot"],
  ["E026", "BLDEA's V.P. Dr. P.G. Halakatti College of Engineering & Technology, Ashram Road, Vijayapura"],
  ["E027", "BMS College of Engineering-Basavanagudi, Bengaluru"],
  ["E028", "BMS Institute of Technology & Management-Yelahanka, Bengaluru"],
  ["E030", "Brindavan College of Engineering-Yelahanka, Bengaluru"],
  ["E032", "C.M.R. Institute of Technology-Brookefield, Bengaluru"],
  ["E033", "Cambridge Institute of Technology, K R Puram, Bengaluru"],
  ["E035", "Channabasaveshwara Institute of Technology-Gubbi, Tumakuru"],
  ["E036", "Chanakya University-Devanahalli, Bengaluru Rural"],
  ["E037", "City Engineering College-Doddakalasandra, Bengaluru"],
  ["E038", "Coorg Institute of Technology-Ponnampet, South Kodagu"],
  ["E039", "Dayananda Sagar Academy of Technology & Management-Kanakapura Road, Bengaluru"],
  ["E040", "Dayananda Sagar College of Engineering-Kumaraswamy Layout, Bengaluru"],
  ["E041", "DON BOSCO Institute of Technology-Kumbalgodu, Bengaluru"],
  ["E042", "Dr. Ambedkar Institute of Technology-Malathahalli, Bengaluru"],
  ["E043", "Yenepoya Institute of Technology (formerly Dr. M V Shetty Institute of Technology)-Moodbidri, Mangaluru"],
  ["E044", "Dr. Shri Shri Shivakumara Mahaswamy College of Engineering-Nelamangala, Bengaluru Rural"],
  ["E045", "HNN College of Engineering - Jayanagar Bengaluru"],
  ["E046", "East Point College of Engineering and Technology-Avalahalli, Bengaluru"],
  ["E048", "East West Institute of Technology-BEL Layout, Bengaluru"],
  ["E049", "Garden City University-Old Madras Road, Bengaluru"],
  ["E050", "Global Academy of Technology-Rajarajeshwari Nagar, Bengaluru"],
  ["E051", "GM Institute of Technology-P B Road, Davangere"],
  ["E053", "Gopalan College of Engineering And Management- Whitefield, Bengaluru"],
  ["E055", "GSSS Institute of Engineering and Technology for Women-Metagalli, Mysuru"],
  ["E056", "H.K.E. Society's P.D.A. College of Engineering-Aiwan E Shahi area, Kalaburagi"],
  ["E058", "Sri Jayachamarajendra College of Engineering (JSS S&T University)-Manasagangothri, Mysuru"],
  ["E059", "Jawaharlal Nehru New College of Engineering (JNNCE)-Swalanga Road, Shivamogga"],
  ["E060", "JSS Academy of Technical Education-Kengeri Main Road, Bengaluru"],
  ["E061", "JSS Science & Technology University-Mysuru"],
  ["E062", "Jain College of Engineering-T.S Nagar, Belagavi"],
  ["E063", "Jnana Vikas Institute of Technology-Bidadi, Ramnagar Taluk, Bengaluru Rural"],
  ["E064", "Jain College Of Engineering & Research-Udyambag, Belagavi"],
  ["E065", "KLE Technological University (Formerly KLE Dr. M.S. Sheshgiri College)-Udyambag, Belagavi"],
  ["E066", "KLE College of Engineering and Technology, Chikodi Dist., Belagavi"],
  ["E067", "K.S School of Engineering And Management-Off Kanakapura Road, Bengaluru"],
  ["E068", "K.S. Institute of Technology-Kanakapura Main Road, Bengaluru"],
  ["E069", "KVG College Of Engineering-Sullia, Dakshina Kannada"],
  ["E070", "Kalpataru Institute of Technology-B H Road, Tiptur"],
  ["E071", "Karavali Institute of Technology- Mangaluru"],
  ["E073", "KLS Gogte Institute of Technology-Udyambag, Belagavi"],
  ["E074", "KLS's Vishwanathrao Deshpande Institute of Technology-Dandeli Road, Haliyal"],
  ["E075", "K. N. S. Institute of Technology-Yelahanka, Bengaluru"],
  ["E076", "M.S. Engineering College-Sadahalli, Bengaluru"],
  ["E077", "M.S. Ramaiah Institute of Technology-MSR Nagar, Bengaluru"],
  ["E078", "Maharaja Institute of Technology Mysore-Belawadi village, Mandya Dist"],
  ["E079", "Malnad College of Engineering-Rangoli Halla, Hassan"],
  ["E080", "Mangalore Institute of Technology & Engineering-Moodbidri, Mangaluru"],
  ["E081", "Moodalakatte Institute of Technology-Moodalakatte, Kundapura"],
  ["E082", "Maharaja Institute of Technology-Thandavapura, Mysuru"],
  ["E083", "Mysuru Royal Institute of Technology-Palahalli, Mandya District"],
  ["E084", "Nagarjuna College of Engineering & Technology-Devanahalli, Bengaluru"],
  ["E085", "The National Institute of Engineering, North Campus-Koorgalli, Mysuru"],
  ["E088", "Navodaya Institute of Technology-Bijangera, Raichur"],
  ["E089", "P.E.S. College of Engineering-PES College Road, Mandya"],
  ["E090", "PES Institute of Technology & Management, Shivamogga"],
  ["E094", "Proudhadevaraya Institute of Technology-TB Dam Road, Hosapete"],
  ["E095", "R V College of Engineering-Mysore Road, Bengaluru"],
  ["E096", "R.L. Jalappa Institute of Technology-Kodigehalli, Doddaballapur"],
  ["E097", "R.R. Institute of Technology-Chikkabanavara, Bengaluru"],
  ["E098", "R.T.E. Society's Rural Engineering College-Hulkoti, Gadag"],
  ["E099", "Raja Rajeswari College of Engineering-Kumbalgodu, Bengaluru"],
  ["E100", "Rajeev Institute of Technology-BM Bypass Road, Hassan"],
  ["E101", "Rajiv Gandhi Institute of Technology, R T Nagar Post, Bengaluru"],
  ["E102", "Rao Bahadur Y Mahabaleswarappa Engineering College-Cantonment, Ballari"],
  ["E104", "RNS Institute of Technology-R R Nagar Post, Bengaluru"],
  ["E105", "Bheemanna Khandre Institute of Technology-Bhalki, Bidar"],
  ["E107", "SJB Institute of Technology-Kengeri, Bengaluru"],
  ["E108", "S J C Institute of Technology-BB Road, Chikkaballapur"],
  ["E109", "S.E.A. College of Engineering & Technology-K R Puram, Bengaluru"],
  ["E110", "SSET's S.G. Balekundri Institute of Technology-Shivabasava Nagar, Belagavi"],
  ["E111", "Hirasugar Institute of Technology- Nidasoshi, Belagavi"],
  ["E112", "Sahyadri College of Engineering and Management-Adyar, Mangaluru"],
  ["E113", "Sai Vidya Institute of Technology-Rajan Kunte, Bengaluru"],
  ["E114", "Sambhram Institute of Technology-Jalahalli East, Bengaluru"],
  ["E116", "Sapthagiri NPS University- Hesaraghatta Main Road, Bengaluru"],
  ["E117", "SDM College of Engineering & Technology, (Tulu Minority)-Kalaghatagi, Dharwad"],
  ["E118", "SDM Institute of Technology, (Tulu Minority)-Ujjire, Dakshina Kannada"],
  ["E119", "SECAB Institute of Engineering & Technology-Nauraspur-Bagalkot Road, Vijayapura"],
  ["E121", "Sri Sairam College of Engineering-Anekal, Bengaluru"],
  ["E122", "Shree Devi Institute of Technology-Kenjar, Mangaluru"],
  ["E123", "Shri Madhwa Vadiraja Institute of Technology & Management-Bantakal, Udupi"],
  ["E124", "Shridevi Institute of Engineering & Technology-Sira Road, Tumakuru"],
  ["E125", "Siddaganga Institute of Technology-B H Road, Tumakuru"],
  ["E126", "Sir M. Visvesvaraya Institute of Technology-Yelahanka, Bengaluru"],
  ["E127", "Sri Jagadguru Murugharajendra University (Formerly SJM Institute of Technology) - Chitradurga"],
  ["E128", "Smt. Kamala and Sri Venkappa M. Agadi College of Engineering & Technology-Laxmeswar, Gadag"],
  ["E132", "Sri Krishna Institute of Technology-Chikkabanavara, Bengaluru"],
  ["E136", "Sri Taralabalu Jagadguru Institute of Technology-Haveri Dist., Ranebennur"],
  ["E137", "Sri Venkateshwara College of Engineering-KIAL Road, Bengaluru"],
  ["E138", "Srinivas Institute of Technology-Hampankatta, Mangaluru"],
  ["E141", "T. John Institute of Technology-Bannerghatta Road, Bengaluru"],
  ["E142", "The National Institute of Engineering, South Campus-Mananthavady Road, Mysuru"],
  ["E143", "Tontadarya College of Engineering-Mundaragi Road, Gadag"],
  ["E144", "Veerappa Nisty Engineering College-Shorapur, Yadgir"],
  ["E145", "Vemana Institute of Technology-Koramangala, Bengaluru"],
  ["E146", "Vidya Vikas Institute of Engineering & Technology-Alnahally, Mysuru"],
  ["E147", "Vidyavardhaka College of Engineering-Gokulam, Mysuru"],
  ["E148", "Vivekananda College of Engineering and Technology-Puttur, Dakshina Kannada"],
  ["E152", "ATME College of Engineering-Bannur Road, Mysuru"],
  ["E156", "Jyothy Institute of Technology-Tathguni, Bengaluru"],
  ["E158", "Shetty Institute of Technology -Shahabad Road, Kalaburagi"],
  ["E159", "Lingaraj Appa Engineering-Gornalli, Bidar"],
  ["E161", "Cambridge Institute of Technology (North Campus)-Kundana, Bengaluru"],
  ["E164", "Reva University-Yelahanka, Bengaluru"],
  ["E165", "Alliance College of Engineering & Design, Alliance University-Anekal, Bengaluru"],
  ["E171", "GITAM (Deemed to be University)-Doddaballapur taluk, Bengaluru"],
  ["E172", "Mysore College of Engineering and Management-Chikkahalli, Mysuru"],
  ["E173", "Presidency University-Yelahanka, Bengaluru"],
  ["E183", "Jain Institute of Technology-Avaragere Village, Davangere"],
  ["E187", "CMR University-Bagalur Chagalatti, Bengaluru"],
  ["E191", "Sir M V School Of Architecture-Yelahanka, Bengaluru"],
  ["E194", "Jain College of Engineering and Technology-Unkal, Hubballi"],
  ["E195", "Navkis College of Engineering -Kandali NH75, Hassan"],
  ["E197", "M.S. Ramaiah University of Applied Sciences-MSR Nagar, Bengaluru"],
  ["E198", "R V Institute of Technology and Management-J P Nagar, Bengaluru"],
  ["E199", "Biluru Gurubasava Mahaswamiji Institute of Technology-Mudhol, Bagalkot"],
  ["E201", "G Madegowda Institute of Technology-Maddur, Mandya District"],
  ["E202", "C Byregowda Institute of Technology-Thoradevandahalli, Kolar"],
  ["E203", "Amruta Institute of Engineering and Management Science-Bidadi, Ramnagar Taluk, Bengaluru Rural"],
  ["E204", "H.K.E. Society's Sir M. Visvesvaraya College of Engineering-Yermarus Camp, Raichur"],
  ["E205", "Vijaya Vittala Institution of Technology-Kothanur, Bengaluru"],
  ["E206", "Cauvery Institute Of Technology-Sundahalli, Mandya"],
  ["E207", "BGS College of Engineering and Technology-Mahalaxmipuram, Bengaluru"],
  ["E208", "A.G.M Rural College of Engineering and Technology-Varur, Hubballi"],
  ["E209", "Aditya College of Engineering and Technology-Yelahanka, Bengaluru"],
  ["E211", "East West College of Engineering-Yelahanka, Bengaluru"],
  ["E212", "Seshadripuram Institute of Technology-Kadakola Industrial Area, Mysuru"],
  ["E214", "Sri Siddhartha School of Engineering-Near Kyathsandra Toll Gate, Tumakuru"],
  ["E215", "Cauvery College of Engineering -KBL Layout, Mysuru"],
  ["E216", "New Ebenezer Institute of Technology-Kothanur, Bengaluru"],
  ["E217", "Harsha Institute of Technology-Nelamangala Taluk, Bangalore Rural"],
  ["E218", "CMN Institute of Technology-Off Magadi Road, Herohalli, Bengaluru"],
  ["E219", "ISBR College of Engineering and Technology-Electronic City, Konappana Agrahara, Bengaluru"],
  ["E220", "Ramaiah University College of Engineering -Jigani, Bengaluru"],
  ["E221", "Koshys Institute of Technology-Hennur Bagalur Main Rd, Bengaluru"],
  ["E222", "Future Forge Engineering Academy-Vidya Nagar, Hubballi"],
  ["E223", "Shri Swami Nagabhushan Gurukul College of Engineering and Technology-Halasangi, Vijayapura"],
  ["E224", "AGM College of Engineering and Technology- Nej-Shamanewadi, Chikkodi"],
];

function initCollegeAutocomplete() {
  const input = document.getElementById("p-name");
  if (!input) return;
  const wrap = document.createElement("div");
  wrap.style.position = "relative";
  input.parentNode.insertBefore(wrap, input);
  wrap.appendChild(input);

  const box = document.createElement("div");
  box.style.cssText = "position:absolute;top:100%;left:0;right:0;z-index:120;background:#fff;border:1px solid var(--ink);border-top:none;max-height:220px;overflow-y:auto;display:none;box-shadow:0 8px 20px rgba(0,0,0,.1);";
  wrap.appendChild(box);

  function renderMatches() {
    const q = input.value.trim().toLowerCase();
    if (!q) { box.style.display = "none"; return; }
    const hits = COMEDK_COLLEGES.filter(([code, name]) =>
      name.toLowerCase().includes(q) || code.toLowerCase().includes(q)
    ).slice(0, 12);
    if (!hits.length) { box.style.display = "none"; return; }
    box.innerHTML = hits.map(([code, name]) =>
      `<div data-code="${code}" data-name="${name.replace(/"/g, "&quot;")}" style="padding:8px 10px;border-bottom:1px solid var(--line);cursor:pointer;font-size:12.5px;">
        <b class="mono" style="color:var(--blue);margin-right:6px;">${code}</b>${name}
      </div>`
    ).join("");
    box.style.display = "block";
    Array.from(box.children).forEach((row) => {
      row.onmouseenter = () => row.style.background = "var(--alt)";
      row.onmouseleave = () => row.style.background = "#fff";
      row.onmousedown = (e) => {
        e.preventDefault();
        input.value = row.dataset.name;
        const codeEl = document.getElementById("p-code");
        if (codeEl) codeEl.value = row.dataset.code;
        box.style.display = "none";
      };
    });
  }

  input.addEventListener("input", renderMatches);
  input.addEventListener("focus", renderMatches);
  input.addEventListener("blur", () => setTimeout(() => { box.style.display = "none"; }, 160));
}

initCollegeAutocomplete();
