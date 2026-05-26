document.addEventListener('click', (event) => {
    const searchResults = document.getElementById('search-results');
    const searchInput = document.getElementById('search-warga');

    if (!searchResults || !searchInput) return;
    if (!searchResults.contains(event.target) && event.target !== searchInput) {
        searchResults.innerHTML = '';
    }
});

const translations = {
    en: {
        'Keluar': 'Logout',
        'Gelap': 'Dark',
        'Masuk': 'Login',
        'Kirim OTP WhatsApp': 'Send WhatsApp OTP',
        'Verifikasi OTP': 'Verify OTP',
        'Login Warga': 'Resident Login',
        'Login Petugas': 'Staff Login',
        'Nomor HP': 'Phone Number',
        'Password': 'Password',
        'Daftar Warga': 'Register Resident',
        'Dashboard Petugas': 'Staff Dashboard',
        'Dashboard Warga': 'Resident Dashboard',
        'Belum Diambil': 'Waiting',
        'Sudah Diambil': 'Picked Up',
        'Warga Aktif': 'Active Residents',
        'Input Paket Masuk': 'Add Incoming Package',
        'Catatan Shift': 'Shift Note',
        'Simpan Catatan': 'Save Note',
        'Daftar Paket Terbaru': 'Latest Packages',
        'Export Excel': 'Export Excel',
        'Catatan Warga': 'Resident Notes',
        'Broadcast Telegram': 'Telegram Broadcast',
        'Tambah Akun Warga': 'Add Resident Account',
        'Akun Petugas': 'Staff Account',
        'Ganti Password': 'Change Password',
        'Tambah Petugas': 'Add Staff',
        'Notifikasi Telegram': 'Telegram Notifications',
        'Lacak Resi': 'Track Receipt',
        'Cek Resi': 'Check Receipt',
        'Catatan untuk Petugas': 'Note for Staff',
        'Kirim Catatan': 'Send Note',
        'Riwayat Paket': 'Package History',
        'Sudah Diambil': 'Picked Up'
    }
};

function applyLanguage(lang) {
    document.documentElement.lang = lang;
    document.querySelectorAll('.lang-select').forEach(select => {
        select.value = lang;
    });
    if (lang === 'id') return;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(node => {
        const original = node.nodeValue.trim();
        if (translations[lang] && translations[lang][original]) {
            node.nodeValue = node.nodeValue.replace(original, translations[lang][original]);
        }
    });
}

function setLanguage(lang) {
    localStorage.setItem('paketAsramaLang', lang);
    if (lang === 'id') {
        location.reload();
        return;
    }
    applyLanguage(lang);
}

function toggleTheme() {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('paketAsramaTheme', next);
}

document.addEventListener('DOMContentLoaded', () => {
    const theme = localStorage.getItem('paketAsramaTheme') || 'light';
    document.documentElement.dataset.theme = theme;
    const lang = localStorage.getItem('paketAsramaLang') || 'id';
    applyLanguage(lang);
});
