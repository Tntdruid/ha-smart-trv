<img src="custom_components/smart_trv/brand/icon@2x.png" alt="Smart TRV" width="128" align="right">

# Smart TRV (PI) – Home Assistant

🇬🇧 [English](README.md) · 🇩🇰 Dansk

Styrer radiatortermostater (Tuya **TV02** og **TRV602** via Zigbee2MQTT, og andre TRV'er, der er en `climate`-entitet) ud fra en **rumsensor** med en PI-regulator, så rummet faktisk rammer målet.

## Hvorfor en TRV ikke rammer målet

En TRV måler temperaturen lige ved den varme radiator, så den tror, rummet er varmere, end det er. Den almindelige løsning er at lægge forskellen mellem TRV-sensoren og rumsensoren oven i setpunktet. Det er en ren proportional korrektion, og en P-regulator ender altid med en fast restafvigelse. Ventilen skal stå lidt åben for at holde rummet varmt, og det kræver, at rummet er lidt *under* målet. Med TV02's 0,5 °C-trin lander det typisk på 21,5 °C, når målet er 22.

Smart TRV tilføjer et **integralled**: så længe rummet er under målet, skubber den langsomt TRV-setpunktet op, indtil afvigelsen er 0.

Afvigelsen ved ren offset-korrektion vokser med varmebehovet. Den er størst om natten, når det er koldest udenfor og radiatoren skal give mest.

Simulering af en langsom stue med kolde nætter og et vindue åbnet 11:15–11:30 (`python tests/simulate_stue.py`), mål 22 °C:

| | Døgnet (uden udluftning) |
|---|---|
| Kun offset-korrektion (P) | 21,39–22,01 °C |
| Smart TRV (PI) | 21,88–22,22 °C |

TRV'erne styres med et setpunkt, ikke ventilåbning i %. Står ventilen allerede helt åben, lærer integralet ikke mere, for et højere setpunkt ændrer ikke noget. Melder TRV'en selv, hvor åben ventilen er (TRV602's `position`), bruger Smart TRV det: 95 % eller mere er helt åben, 5 % eller mindre er lukket. Ellers regner den ventilen for helt åben, når setpunktet ligger mindst 2 °C over det, TRV'en selv måler. Med lune radiatorer (fjernvarme) måler TRV'en kun ca. 1 °C over rummet, også mens den varmer, så en grænse på 1 °C fik integralet til at stå stille og rummet til at blive under målet (`python tests/simulate_lukewarm.py`). Det forhindrer, at en kold radiator om natten "pumper" det lærte offset op, så rummet bliver for varmt, når solen kommer. Er ventilen helt åben i over 2 timer, uden at TRV'en måler varmere, og er rummet samtidig faldet 0,5 °C eller stadig mindst 1 °C under målet, skriver forklaringen, at radiatoren nok er kold.

Integralet lærer højst med 0,3 °C afvigelse ad gangen. Store afvigelser, fx efter udluftning, klares af P-leddet, så integralet ikke "pumper sig op" og giver overshoot om eftermiddagen.

## Understøttede TRV'er

Alle TRV'er, der i Home Assistant er en `climate`-entitet med setpunkt og egen temperaturmåling. Testet mod:

| | Sluk ved åbent vindue | "Varmer"-status | Bemærk |
|---|---|---|---|
| Tuya **TV02** | `hvac_mode: off` | gættes ud fra setpunkt og TRV'ens måling | kun 0,5 °C-trin |
| Tuya **TRV602** | preset `off` (den har ingen hvac off) | fra TRV'ens `running_state` | i Z2M: sæt **`max_temperature` til 35 °C** (ellers afviser den Smart TRV's setpunkter over max, og varmer aldrig), og `mode` til **comfort** (`eco` åbner/lukker kun helt) |

Har en TRV hverken hvac off eller preset off, sætter Smart TRV den til laveste setpunkt, mens vinduet er åbent.

Tager en TRV ikke imod det setpunkt, Smart TRV sender (den viser stadig noget andet efter 10 minutter), skriver forklaringen en ⚠️-advarsel om det.

## Installation

**Med HACS eller Marketplace (anbefalet):** I Home Assistant 2026.11+ ligger HACS indbygget under **Indstillinger → Marketplace**.

1. Åbn HACS/Marketplace, søg efter **Smart TRV (PI)** → **Download**.
2. Genstart Home Assistant.
3. **Indstillinger → Enheder og tjenester → Tilføj integration → "Smart TRV (PI)"**.

HACS giver besked, når der kommer en ny version.

**Manuelt:** Kopiér mappen `custom_components/smart_trv` til `/config/custom_components/smart_trv` og genstart Home Assistant.

Ved opsætningen vælger du rumsensor, en eller flere TRV'er og eventuelt vinduessensorer.

Før du starter:

- **Slå anden styring af rummets TRV'er fra**, fx andre termostat-integrationer eller automationer, der sætter TRV'ens temperatur. Ellers kæmper de om den.
- **Sæt `local_temperature_calibration` til 0** på TRV'erne i Zigbee2MQTT. Et gammelt offset fra en tidligere styring skader ikke, men så starter regulatoren fra et kendt udgangspunkt.
- Integrationen sætter selv TRV'erne i preset `manual`, så deres interne ugeplan ikke overskriver setpunktet.

Brug den nye `climate.<navn>`-entitet i dit dashboard og dine automationer i stedet for TRV'en direkte.

## Indstillinger

Du vælger kun det, der beskriver huset: rumsensor, TRV'er, vinduer/døre med timere, natplan, udesensor og forvarmning til/fra. Så sætter du målet, fx 22 °C, og Smart TRV klarer resten:

| Hvad | Hvordan |
|---|---|
| Kp og Ki | Tuner sig selv en gang i døgnet (se `kp`, `ki` og `last_tuning` på klimaentiteten) |
| TRV-trin | Aflæses fra TRV'en (`target_temp_step`), ellers 0,5 °C |
| Max boost / sænkning | Fast 6 °C over og 3 °C under målet |
| Interval | Fast 5 min. Nye målinger vises med det samme, men TRV'en får kun nyt setpunkt ved reguleringen, og kun når det har flyttet sig mindst ét TRV-trin. Det holder motoren i ro: ca. 20 ændringer i døgnet i stedet for flere hundrede (`python tests/simulate_chatter.py`) |

Under den sammenklappede **Avanceret**-sektion kan man slå tuningen fra og ændre startværdierne for Kp/Ki og styrken af udetemperatur-kompenseringen. Det behøver man ikke.

## Vinduer og døre

Vælg vindues- og dørsensorer under **Konfigurer**. Så slukker Smart TRV TRV'erne, mens der er åbent, og læringen står på pause imens. To timere pr. rum:

| Felt | Standard | Betydning |
|---|---|---|
| Sluk efter åben | 60 sek. | Hvor længe der skal være åbent, før TRV'erne slukkes. En dør, man går igennem, slukker ikke varmen |
| Tænd igen efter lukket | 0 sek. | Hvor længe der skal være lukket, før varmen starter igen |

Mens timeren kører, står der fx "🪟 Vindue/dør åben: slukker om 45 sek." i forklaringen. Står vinduet allerede åbent, når Home Assistant starter, slukkes der med det samme.

### Uden vinduessensor

Har rummet ingen vindues- eller dørsensorer, holder Smart TRV øje med temperaturen. Falder den mindst 0,6 °C på 15 minutter, er et vindue nok åbent, og TRV'erne slukkes, til rummet er blevet 0,2 °C varmere igen, dog højst i 30 minutter. Afkøling efter et bad eller en brændeovn tæller ikke, og det gør mildt vejr (under 8 °C forskel på ude og inde) heller ikke. I forklaringen står der "🪟 Temperaturen faldt hurtigt". Sidder rumsensoren langt fra vinduet, opdager den måske ikke en kort udluftning. Kan slås fra under Konfigurer → *Opdag åbent vindue uden sensor*.

## Nattemperatur pr. rum

1. Lav en tidsplan i Home Assistant (Indstillinger → Enheder og tjenester → Hjælpere → Tidsplan), fx `schedule.christian_nat_varme`, der er **tændt om natten**. Flere rum kan godt dele samme plan.
2. På rummet: **Konfigurer → Natplan** → vælg tidsplanen. En `input_boolean` eller `binary_sensor` virker også.
3. Indstil **Nattemperatur** (`number.<rum>_night_temperature`) på enhedssiden eller dashboardet. Hvert rum har sin egen.

Når planen er tændt, styrer rummet efter nattemperaturen, og forklaringen starter med 🌙. Termostatkortet viser altid det aktuelle mål. Drejer du på det om natten, ændrer du nattemperaturen, og om dagen ændrer du dagtemperaturen. Skiftet mellem dag og nat lærer ikke integralet noget forkert, fordi ventilen står helt lukket eller helt åben, mens rummet skifter temperatur.

## Smart TRV-kortet

Integrationen har sit eget dashboardkort, som den selv indlæser. Du skal ikke tilføje nogen ressource.

Rediger dashboard → **Tilføj kort** → søg **"Smart TRV"** → vælg rummet. Eller i YAML:

```yaml
type: custom:smart-trv-card
entity: climate.stue_varme_test
show_graph: true        # 24 timers graf af rum vs. mål
show_stats: true        # de fire tal
show_explanation: true  # forklaringen
show_warnings: true     # ⚠️-advarsler
show_night: true        # nattemperatur
```

Alle fem kan slås til og fra i kortets indstillinger. Slår du dem alle fra, får du et kompakt kort med navn, status, rumtemperatur og mål med −/+. Det passer fx godt til "Hele huset". Er der en skjult advarsel, viser status-mærket ⚠️.

Kortet viser:
- Rumtemperatur og mål med −/+ (venter, til du holder op med at klikke, før det sender)
- Status (Varmer, Ventil lukket, Vindue åbent, 🌙 nat) og tænd/sluk
- TRV-setpunkt, hvad TRV'en måler, lært offset og afvigelse
- Forklaringen i en sætning, med ⚠️-advarsler fremhævet
- Nattemperatur med −/+

Klik på en værdi for at se dens historik. Kortet finder selv rummets sensorer, så du skal kun vælge climate-entiteten.

**Viser kortet "Konfigurationsfejl", eller snurrer det i kortvælgeren?** Så er den automatiske indlæsning ikke slået igennem. Tilføj kortet som ressource (Indstillinger → Betjeningspaneler → ⋮ → Ressourcer → Tilføj, type *JavaScript-modul*):

- `/smart_trv/smart-trv-card.js`: integrationen leverer selv filen, så den altid følger med, når du opdaterer.
- eller kopiér `custom_components/smart_trv/frontend/smart-trv-card.js` til `/config/www/` og brug `/local/smart-trv-card.js`. Husk så at kopiere den igen ved hver opdatering, og sæt fx `?v=0.3.2` bag adressen, så browseren henter den nye version.

Preview uden Home Assistant: `python -m http.server` i repoet, og åbn `http://localhost:8000/tests/card_preview.html`.

## Forvarmning

Bruger rummet en **tidsplan** som natplan, starter Smart TRV varmen så tidligt, at rummet *er* på dagtemperatur, når natten slutter (tidsplanens `next_event`). Den forvarmer højst 6 timer før. Mens den gør det, står der "☀️ Forvarmer: rummet skal være 22,0 °C kl. 06:00" i forklaringen. Kan slås fra under Konfigurer → *Forvarm før natten slutter*.

Den lærer selv tre ting om hvert rum:

- **Radiatorens opstart:** hvor lang tid der går, fra ventilen åbner, til rummet begynder at blive varmere (radiatoren og vandet i den skal varmes op først). Måles hver gang ventilen åbner efter at have været lukket i mindst en time. Starter med 20 min.
- **Opvarmningshastighed og vejret:** hvor hurtigt rummet derefter bliver varmere (°C/time), og hvor meget langsommere det går, når det er koldt udenfor. Med en udeføler måler den, hvor hurtigt rummet køler af om natten med lukket ventil. Et rum, der taber varmen hurtigt, varmer også langsommere op en kold morgen, så den starter tidligere, når det er koldt, og senere, når det er mildt. Når den har varmet op i forskelligt vejr, bruger den de målinger direkte.
- **Hver morgens resultat:** var rummet ikke varmt nok, da natten sluttede, starter den tidligere næste gang. Var det varmt mere end 30 min for tidligt, starter den lidt senere. Morgener med åbent vindue eller bad lærer den ikke noget af.

Du kan se, hvad den har lært, under **Diagnostik** på rummets enhedsside:

| Sensor | Viser |
|---|---|
| Radiatorens opstart | Minutter fra ventilen åbner, til rummet begynder at blive varmere |
| Opvarmningshastighed | °C/time ved fuld varme i det nuværende vejr |
| Forvarmningsfaktor | Morgen-korrektionen: over 1 starter tidligere, under 1 senere |
| Sidste forvarmning | Hvad sidste morgen lærte den, f.eks. "Forvarmningen kom 0,3 °C for sent: starter tidligere fremover" |

Simulering (`python tests/simulate_preheat.py`) af 5 × 3 uger, hvor vejret skifter fra dag til dag, med en langsom radiator, de sidste 14 morgener i hver:

| | Morgener for sent | Værst | Varm for tidligt (gennemsnit) |
|---|---|---|---|
| Før (én hastighed, +20 %) | 8 af 70 | 1,0 °C for lidt | 32 min |
| Nu | 4 af 70 | 0,3 °C for lidt | 15 min |

## Ude og ferie

Vælg, hvem der tæller som hjemme, under Konfigurer → *Hjemme*, fx `zone.home` (antal personer hjemme) eller en person. Har ingen været hjemme i 30 minutter, holder rummet sin **Ude-temperatur** (`number.<rum>_away_temperature`, 17 °C fra start, indstilles på enhedssiden). Den skifter tilbage til den normale temperatur, så snart nogen er hjemme. Om natten bruges den laveste af ude- og nattemperaturen.

Til ferie vælger du også en `input_datetime` under *Hjem fra ferie* og sætter den til, hvornår I kommer hjem. Mens ingen er hjemme, holder rummet ude-temperaturen og forvarmer, så det er varmt, når I kommer, ud fra det, forvarmningen har lært om rummet. Bliver I forsinket, holder den varmen i 12 timer efter hjemkomsttidspunktet. I forklaringen står der "🏠 Ingen hjemme" eller "🧳 Ferie".

## Sommer

Med en udeføler slukker Smart TRV varmen, når gennemsnittet udenfor over et døgn har ligget over 16 °C i et døgn, og tænder igen, når gennemsnittet kommer under 14 °C. Så regulerer TRV'erne ikke hele sommeren og bruger mindre batteri. Imens åbner den hver ventil i 10 minutter en gang om ugen (mellem kl. 10 og 16), så den ikke sætter sig fast til efteråret. Kan slås fra under Konfigurer → *Sluk om sommeren*.

## Sol

På solrige dage kan solen varme et rum over målet, og så har radiatoren allerede varmet. Med en vejr-entitet i Home Assistant (fx `weather.forecast_home`) lærer Smart TRV for hver time på dagen, hvor meget TRV'en skal skrues ned, når det er solrigt, og gør det en halv time før. Blev rummet alligevel for varmt, skruer den lidt mere ned næste solrige dag. Lå rummet derefter under målet, skruer den mindre ned. Let skyet tæller halvt. `sensor.<rum>_sun_reduction` (diagnostik) viser, hvor meget den skruer ned lige nu. Kan slås fra under Konfigurer → *Lær af solen*.

I en rummodel, hvor solen varmer rummet fra kl. 13 til 17 på solrige dage, efter to uger:

| Solvarme | Gennemsnitlig afvigelse kl. 10-20 | Højest | Lavest |
|---|---|---|---|
| Moderat, før | 0,10 °C | +0,25 °C | −0,25 °C |
| Moderat, nu | 0,06 °C | +0,13 °C | −0,15 °C |
| Kraftig, før | 0,36 °C | +0,78 °C | −0,31 °C |
| Kraftig, nu | 0,22 °C | +0,55 °C | −0,24 °C |

Med kraftig sol bliver rummet stadig varmere end målet: en lukket ventil kan ikke køle det.

## Varmetid

`sensor.<rum>_heating_today` viser, hvor mange timer rummet har varmet i dag (den starter forfra ved midnat), og `sensor.<rum>_heating_total` lægger al tiden sammen. Home Assistant gemmer statistik for begge, så et *Statistikgraf*-kort med "ændring" viser varmetiden pr. dag, uge eller måned for hvert rum side om side.

### I forhold til vejret

`sensor.<rum>_heating_vs_normal` viser, hvor mange procent mere eller mindre rummet har varmet den seneste uge, end det plejer i samme vejr. Den lærer sammenhængen mellem varme og udetemperatur ud fra de fire uger før. Så kan du se, om fx en lavere nattemperatur sparer noget. Bruger rummet mindst 30 % mere end normalt, kommer der en ⚠️ i forklaringen: måske står et vindue på klem, eller en ventil lukker ikke.

- Kræver en udeføler og mindst to ugers data. Indtil da viser den *ukendt*. Dage med ferie, sommer eller slukket varme tæller ikke med.
- Det er ikke kWh, men hvor meget ventilen har været åben. TRV602 melder det selv. En TV02 gør ikke, så dér regner Smart TRV både med en ventil, der åbner hurtigt, og en, der åbner langsomt, og viser kun den ændring, begge er enige om. Tallet kan derfor være for lavt, eller 0, selv om der er en forskel.
- Efter en måned er den nye måde at varme på blevet det normale, og tallet går mod 0 igen.

I simuleringen (`python tests/simulate_insight.py`) gav skiftende vejr alene ingen falske advarsler, og usikkerheden var ca. ±5 %. 50 % mere varmetab gav advarsel i 10 af 10 rum, når ventilen åbnede hurtigt, men kun i 1 af 10, når den åbnede langsomt og ikke selv meldte sin position.

## Skimmel

Skimmel gror, hvor luften møder en kold væg, især i hjørner og bag møbler. Med en udeføler og en fugtsensor på samme enhed som rumsensoren (fx en SHT4x) anslår Smart TRV fugten ved de koldeste steder på ydervæggene: `sensor.<rum>_wall_humidity`, gennemsnit over en uge, så et bad eller en enkelt fugtig dag ikke tæller. Tallet er altid højere end rummets egen fugt, fordi luften er koldere ved væggen: 50 % i rummet ved 21 °C er ca. 75 % i hjørnet, når det er 0 °C udenfor.

Når den 80 % efter mindst en uges målinger, tænder `binary_sensor.<rum>_mold_risk`, og der kommer en ⚠️ i forklaringen med råd om at lufte ud. Den slukker igen under 75 %, så det kan tage nogle dage med udluftning. Imens halveres natsænkningen, fordi et koldt rum giver koldere og fugtigere vægge: er dagen 21 °C og natten 18 °C, holder rummet 19,5 °C. Drejer du selv på termostaten om natten, gælder din temperatur resten af natten. Den mindre natsænkning kan slås fra under Konfigurer → *Beskyt mod skimmel*. Advarslen bliver.

Tallet er et skøn for et typisk koldt hjørne (temperaturfaktor 0,7). Et velisoleret hus har varmere vægge, og en dårligt isoleret væg kan være koldere.

## Udetemperatur

Vælg en udesensor under Konfigurer (fx `sensor.ude_ude_temperatur`). Så lægger Smart TRV `0,1 × (mål − ude)` oven i TRV-setpunktet og reagerer på kolde nætter, *før* rummet bliver koldt. Det lærte offset tager sig af resten. I simuleringen halveres svinget på en normal dag (21,75–22,24 → 21,89–22,13 °C). Tilføjes udesensoren til et rum, der allerede har lært, trækkes kompenseringen fra det lærte, så setpunktet ikke springer.

## Overvågning af TRV'er

`binary_sensor.<rum>_problem` tænder, når en TRV har været **offline i 15 minutter** (så en genstart, hvor Zigbee2MQTT starter efter Home Assistant, eller et kort udfald ikke tæller med), ikke har meldt sig i **6 timer**, eller har **under 20 % batteri**. Batterisensoren findes selv via TRV'ens enhed. Problemet står også som ⚠️ i forklaringen, og fanen **Hele huset** i dashboard-skabelonen samler alle rum og deres problemer. Brug sensoren i en automation, hvis du vil have en notifikation.

## Ventil der ikke lukker

Har Smart TRV bedt TRV'en lukke i over 2 timer, men måler TRV'en stadig mindst 1 °C over rummet uden at være kølet mindst 0,5 °C af, er radiatoren stadig varm. Så advarer forklaringen om, at ventilen ikke lukker helt (fx adapterens højde eller låseskrue, eller TRV'ens ventil-kalibrering). En solrig dag giver ikke advarslen, for så er TRV'en ikke mærkbart varmere end rummet.

## Bad og madlavning

Stiger rumtemperaturen 0,6 °C eller mere på 15 minutter, eller fugten 8 procentpoint eller mere, er det et bad, madlavning eller lignende og ikke radiatoren. Så holder Smart TRV læringen på pause i 60 minutter, så et bad ikke trækker det lærte offset ned. Reguleringen kører videre som normalt imens. Fugtsensoren findes automatisk på samme enhed som rumsensoren (fx en SHT4x). Forklaringen viser "🚿 … læringen holder pause til kl. 08:15".

## Brændeovn og andre varmekilder

Er pludselig varme der stadig 45 minutter senere, og er rummet mindst 1 °C varmere end før og 0,5 °C over dagtemperaturen, regner Smart TRV det som en ekstra varmekilde, fx en brændeovn. TRV'erne forbliver bare lukkede som altid, men al læring (offset, tuning og forvarmning) holder pause, til rummet er tilbage inden for 0,2 °C af dagtemperaturen og har ligget der i 30 minutter, uanset hvor mange timer det tager (højst 24 timer efter den seneste pludselige varme). Stiger fugten, er det et bad og ikke en brændeovn.

I forklaringen står der "🔥 Ekstra varmekilde", og `binary_sensor.<rum>_heat_source` er tændt imens, så du kan bruge den i en automation.

Når varmen også ud til andre rum? Vælg dem på rummet med brændeovnen under Konfigurer → *Varmen når også ud til*. De holder så pause med at lære, mens ovnen brænder, og indtil de er kølet ned til deres eget mål igen. I deres forklaring står der "🔥 Varme fra et andet rum".

## Automatisk tuning

En gang i døgnet ser Smart TRV på, hvordan rummet har opført sig, når det regulerer roligt. Opstarten om morgenen, udluftning og helt åben ventil tæller ikke med.
- Svingede rummet frem og tilbage: Kp −15 % og Ki −10 %.
- Lå det typisk mere end 0,12 °C fra målet uden at svinge: Kp +15 % og Ki +20 %.
- Ellers: ingen ændring.

Grænser: Kp 1–6 og Ki 0,3–3. Klimaentiteten viser de aktuelle `kp`, `ki` og `last_tuning`. Ændrer du selv Kp/Ki under Konfigurer, starter tuningen forfra fra dine værdier. Kan slås fra under *Automatisk tuning af Kp/Ki*.

## Se hvad den laver

Integrationen laver sensorer, der kan vises som grafer (eksempel for "Stue"):

| Sensor | Viser |
|---|---|
| `sensor.stue_status` | Varmer / Ventil lukket / Vindue åbent / Slukket / Ingen rummåling. Attributten `explanation` forklarer i en sætning, hvad den gør og hvorfor |
| `sensor.stue_trv_setpoint` | Hvad TV02 har fået besked på |
| `sensor.stue_trv_temperature` | Hvad TV02 selv måler |
| `sensor.stue_error` | Mål minus rumtemperatur |
| `sensor.stue_p_term` | Den direkte reaktion på afvigelsen |
| `sensor.stue_integral` | Det lærte offset. Når den flader ud, har den lært rummet |

**Færdigt dashboard, der finder dine entiteter selv:**

1. Åbn **Udviklerværktøjer → Skabelon**, slet indholdet i venstre side, og indsæt hele [dashboard/generate_dashboard.jinja](dashboard/generate_dashboard.jinja).
2. Kopiér resultatet i højre side.
3. Lav et nyt dashboard → ✏️ Rediger → ⋮ → *Rå konfigurationseditor*, og indsæt det.

Du får én fane pr. Smart TRV-rum, uanset hvad du har kaldt dem. Hver fane viser forklaringen lige nu, grafer for rum/mål, TRV og regulatoren, plus en logbog over, hvad den har gjort. Tilføjer du flere rum senere, så kør skabelonen igen.

Tjenesten `smart_trv.reset_integral` nulstiller det lærte offset, fx hvis du flytter rumsensoren.

Det lærte offset, Kp/Ki og opvarmningshastigheden gemmes ved genstart.

**Sprog:** Indstillinger, sensornavne, status, kortet, forklaringen og dashboard-skabelonen følger Home Assistants sprog (dansk eller engelsk).
