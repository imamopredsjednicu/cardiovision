# ❤ CardioVision

CardioVision je desktop aplikacija u Pythonu za analizu EKG signala, rano otkrivanje srčanih aritmija i vođenje kartona pacijenata. Projekt je izrađen za Natjecanje iz informatike (kategorija Razvoj softvera).

> **Napomena:** CardioVision je istraživački i edukativni projekt. **Nije certificirani medicinski uređaj** i ne smije se koristiti za postavljanje dijagnoze ni za donošenje kliničkih odluka.

## Glavne mogućnosti

- **Nadzorna ploča**: broj pacijenata i EKG zapisa u bazi, zadnji uvezeni zapis, sažetak zadnje analize i gumbi za brzu navigaciju.
- **Pacijenti**: unos pacijenata (s provjerom podataka) i povezivanje EKG zapisa s pacijentom.
- **Analiza EKG-a**:
  - učitavanje PhysioNet zapisa (WFDB `.dat`/`.hea`) iz datoteke ili iz baze,
  - prikaz sirovog ili filtriranog signala u prozoru od 5, 10, 30 ili 60 s s klizačem,
  - detekcija R-vrhova i izračun prosječnog BPM-a,
  - klasifikacija otkucaja na normalne (**N**, plavo) i aritmične (**A**, crveno),
  - broj N/A otkucaja u trenutnom prozoru i u cijelom zapisu,
  - gumbi „Prethodna” / „Sljedeća aritmija” i popis vremena aritmija za brzi skok,
  - procjena točnosti prema referentnim anotacijama (`.atr`) ako postoje,
  - izvoz PDF nalaza s grafom i rezultatima.
- **Svijetla i tamna tema** (CustomTkinter), koju prati i graf.

## Tehnološki stog

| Područje | Knjižnice |
|---|---|
| Sučelje | CustomTkinter, Matplotlib |
| Obrada signala | NumPy, SciPy, Pandas, scikit-learn, wfdb |
| Baza podataka | SQLite (`sqlite3`) |
| Izvješća i testovi | fpdf2, pytest |
| Izvor podataka | PhysioNet, MIT-BIH Arrhythmia Database (WFDB: `.dat`, `.hea`, `.atr`) |

## Arhitektura i struktura mapa

Aplikacija je podijeljena u tri sloja: sučelje (`gui/`) poziva čiste funkcije za obradu signala (`backend/`) i funkcije za rad s bazom (`database/`). Backend ne ovisi o sučelju, pa se može zasebno testirati.

```
cardiovision/
├── main.py                       # ulazna točka: inicijalizira bazu i pokreće aplikaciju
├── requirements.txt
├── gui/
│   ├── app.py                    # glavni prozor, bočna traka, navigacija i odabir teme
│   └── views/
│       ├── dashboard.py          # nadzorna ploča
│       ├── patients.py           # pacijenti i uvoz EKG zapisa
│       └── ecg_view.py           # graf, analiza, navigacija po aritmijama, PDF izvoz
├── backend/
│   ├── ecg_loader.py             # učitavanje WFDB zapisa i anotacija
│   ├── signal_processor.py       # Butterworthov pojasni filter (0,5 – 45 Hz)
│   ├── ecg_analyzer.py           # detekcija R-vrhova i izračun BPM-a
│   ├── arrhythmia_classifier.py  # klasifikacija otkucaja iz RR-intervala
│   └── pdf_generator.py          # generiranje PDF nalaza
├── database/
│   ├── schema.sql                # tablice patients i ecg_records
│   └── db_manager.py             # konekcija, inicijalizacija i upiti
└── tests/                        # pytest testovi za backend i bazu
```

Baza `cardiovision.db` automatski se stvara u korijenu projekta pri prvom pokretanju.

## Instalacija i pokretanje

Potreban je Python 3 (preporučeno 3.10 ili noviji) s podrškom za Tkinter (na Debianu/Ubuntuu paket `python3-tk`).

```bash
git clone https://github.com/imamopredsjednicu/cardiovision
cd cardiovision

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

python3 main.py
```

## Rad s EKG zapisima

1. **Podatci**: preuzmite zapise iz [MIT-BIH Arrhythmia Database](https://physionet.org/content/mitdb/) (npr. `100.dat`, `100.hea`, `100.atr`) i spremite ih u mapu `data/` (mapa se ne prati u Gitu). Za učitavanje su obavezne `.dat` i `.hea` datoteke, a `.atr` je potreban samo za procjenu točnosti.
2. **Uvoz**: na ekranu *Pacijenti* unesite pacijenta i povežite s njim EKG zapis. Zapis možete otvoriti i izravno na ekranu *Analiza EKG-a*, bez pacijenta.
3. **Filtriranje**: signal prolazi kroz Butterworthov pojasni filter (0,5 – 45 Hz, `filtfilt`, bez faznog pomaka) koji uklanja pomak osnovne linije i visokofrekventni šum.
4. **R-vrhovi i BPM**: R-vrhovi se traže u filtriranom signalu (`scipy.signal.find_peaks`) s pragom iz 99. percentila i minimalnim razmakom između otkucaja. BPM se računa iz prosječnog RR-intervala.
5. **Aritmije (N/A)**: otkucaj je aritmičan (**A**) ako njegov RR-interval odstupa više od 20 % od lokalnog medijana okolnih otkucaja (prerani ili zakašnjeli otkucaj), a ostali su normalni (**N**). Ako postoje `.atr` anotacije, rezultat se uspoređuje s njima i prikazuje se točnost.
6. **Pregled**: gumbom „Sljedeća aritmija” ili odabirom vremena s popisa prozor se centrira na aritmiju. Ispod grafa piše koliko je N/A otkucaja u trenutnom prozoru, a posebno je naznačeno ako u prozoru nema aritmija.
7. **PDF nalaz**: gumb „Izvezi PDF nalaz” sprema podatke o pacijentu, BPM, broj otkucaja, udio aritmija i trenutni graf (uvijek u svijetloj temi).

## Testovi

```bash
pytest -v
```

Testovi pokrivaju filtriranje, detekciju R-vrhova, klasifikaciju aritmija, generiranje PDF-a i rad s bazom. Testovi baze koriste privremenu bazu, pa se `cardiovision.db` ne mijenja.

## Format rezultata analize

Funkcije iz `backend/` vraćaju jednostavne Python strukture (NumPy polja, brojeve, liste i rječnike), pa ih sučelje može izravno prikazati:

| Funkcija | Povratna vrijednost |
|---|---|
| `ecg_loader.get_ecg_summary(path)` | rječnik s podatcima o zapisu (`record_name`, `sample_rate`, `channel_0_signal` …) |
| `signal_processor.process_record_signals(summary)` | rječnik `{"raw": ..., "filtered": ...}` |
| `ecg_analyzer.detect_r_peaks(signal, fs)` | NumPy polje indeksa uzoraka R-vrhova |
| `ecg_analyzer.calculate_bpm(r_peaks, fs)` | BPM zaokružen na jednu decimalu ili `None` |
| `ecg_analyzer.analyze_ecg_record(filtered, fs)` | rječnik `{"r_peaks": ..., "bpm": ...}` |
| `arrhythmia_classifier.detect_arrhythmias(signal, r_peaks, fs)` | `(indeksi aritmičnih R-vrhova, udio aritmija 0 – 1)` |
| `pdf_generator.generate_pdf_report(patient, analysis, graph, output)` | putanja do spremljenog PDF-a |
