# Osmund Energi til Home Assistant

*[Read in English](README.md)*

Uofficiel, community-vedligeholdt Home Assistant-integration til det danske elselskab **Osmund Energi**, baseret på det officielle [Osmund Energi API](https://osmundenergi.dk/docs/osmund-api/openapi.yaml).

> [!NOTE]
> Denne integration er et uafhængigt projekt og er **ikke tilknyttet, godkendt eller understøttet af Osmund Energi eller os.energy**. Osmund Energi API'et er i beta og kræver **Osmund Plus** på mindst én lokation; endpoints og datastruktur kan ændre sig uden varsel.

## Installation

### Hurtig installation (My Home Assistant-link)

[![Åbn din Home Assistant-instans og åbn repositoriet i Home Assistant Marketplace eller HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=alrekr&repository=hass-osmund&category=integration)

Klik på knappen ovenfor for at åbne repositoriet direkte i **Home Assistant Marketplace** (2026.11+) eller **HACS** (< 2026.11), bekræft tilføjelsen som brugerdefineret repository hvis du bliver spurgt, og vælg **Installér** / **Download**.

### Home Assistant Marketplace (2026.11 og nyere)

Da integrationen endnu ikke findes i det almindelige Marketplace-katalog, tilføjes den via GitHub-link:

1. Gå til **Indstillinger → Marketplace** i Home Assistant (første gang skal du acceptere advarslen om community-indhold).
2. Vælg **Tilføj fra link** (*Add from link*) øverst til højre.
3. Hvis du bliver bedt om at forbinde GitHub, skal du følge trinnene på skærmen (Marketplace kræver en GitHub-forbindelse for at tilføje brugerdefinerede repositories via link; forbindelsen læser kun offentlige repository-oplysninger).
4. Under **GitHub-link** indtastes:
   ```text
   https://github.com/alrekr/hass-osmund
   ```
   *(Du kan også nøjes med `alrekr/hass-osmund`.)*
5. Vælg **Tilføj** (*Add*). Hvis Marketplace ikke selv kan genkende typen, vælg **Integration** under **Type** og klik **Tilføj** igen.
6. Åbn **Osmund Energi** i listen, og vælg **Installér** (og bekræft versionen).
7. Home Assistant åbner normalt opsætningsguiden med det samme — hvis ikke (eller hvis du bliver bedt om at genstarte først), genstart og fortsæt til [Opsætning](#opsætning).

### HACS (Home Assistant 2026.10 og ældre)

1. Åbn **HACS** i Home Assistant.
2. Åbn **⋮**-menuen øverst til højre, og vælg **Brugerdefinerede repositories** (*Custom repositories*).
3. Indtast `https://github.com/alrekr/hass-osmund`, vælg kategorien **Integration**, og klik **Tilføj**.
4. Søg efter **Osmund Energi**, vælg **Download**, og genstart Home Assistant.

## Funktioner

- **Elpriser (pr. lokation):** Aktuel pris (inkl./ekskl. moms), spotpris, samlet nettarif, næste intervalpris, dagens og morgendagens min./maks./gennemsnit samt tidspunkt for laveste pris i dag. Understøtter automatisk (`PT15M` / `PT1H` efter målerens opløsning) eller manuel opløsning via Indstillinger, med lokale kvartersskift uden ekstra API-kald.
- **Fuld priskurve-handling (`osmund_energi.get_prices`):** Returnerer cachelagrede prisintervaller og priskomponenter (`spot`, `tariff`, `tax`, `supplier`) for `today`, `tomorrow` eller `both` med 0 ekstra API-kald, når priserne allerede er i cachen.
- **Forbrug, standby, beregnede omkostninger og fakturaer:** Markørstyret polling (`consumptionThrough` / `ratedThrough`) holder antallet af forespørgsler langt under Osmunds rate limits, mens forbrug, månedligt standbyforbrug, beregnede dags-/månedsomkostninger og fakturaer opdateres løbende.
- **Historisk statistik til Energidashboard:** Importerer automatisk forsinket timeforbrug (`PT1H`) og daglige beregnede omkostninger til Home Assistants langtidsstatistik på de præcise historiske tidspunkter.
- **Privatlivsbevidst diagnostik og dansk brugerflade:** Skjuler altid din API-nøgle i diagnostik, har valgfri skjuling af lokationsnavne og leveres på både dansk og engelsk.

## Opsætning

1. Opret en personlig API-nøgle på [Osmund Energi – Min side](https://osmundenergi.dk/min-side#api) under **API-adgang** (starter med `osm_`).
2. Tilføj integrationen i Home Assistant:

[![Åbn din Home Assistant-instans og start opsætning af en ny integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=osmund_energi)

Eller gå til **Indstillinger → Enheder og tjenester → Tilføj integration**, søg efter **Osmund Energi**, og indtast din API-nøgle. Home Assistant gemmer nøglen sikkert i sin interne konfigurationslagring.

### Indstillinger og nøglerotation

- **Indstillinger (`Konfigurer`):** Vælg opløsning på elpriser (**Automatisk**, **Time** eller **Kvarter**), samt om lokationsnavne skal skjules ved eksport af diagnostik (anbefales, hvis dit lokationsnavn i appen indeholder en vejnavnsadresse).
- **Omkonfigurer:** Udskift din API-nøgle proaktivt, før den udløber (**Indstillinger → Enheder og tjenester → Osmund Energi → ⋮ → Omkonfigurer**). Integrationen bekræfter, at den nye nøgle tilhører den samme Osmund-konto.
- **Gengodkendelse og udløbsadvarsel:** Home Assistant viser automatisk en reparation/advarsel, når din API-nøgle har 30 dage eller mindre tilbage, og beder om gengodkendelse, hvis nøglen udløber eller tilbagekaldes.

### Opsætning i Energidashboard

Forbrugsdata er **ikke i realtid** — måledata indsamles af dit lokale netselskab og indsendes til Energinets [DataHub](https://energinet.dk/data-om-energi/datahub/) (jf. Forskrift D1), før Osmund Energi modtager dem. Fordi leveringer fra DataHub typisk ankommer **14–43 timer** efter hver time (og enkelte forsinkede målinger kan dukke op flere dage senere), importerer integrationen historiske data direkte til Home Assistants eksterne langtidsstatistik, så graferne passer med de faktiske timer:

1. Gå til **Indstillinger → Dashboards → Energi → Elnet → Tilføj forbrug**.
2. Vælg `osmund_energi:<location_id>_energy_consumption` (timeforbrug i kWh).
3. Under omkostningssporing vælges **Brug en entitet, der sporer de samlede omkostninger**, og vælg `osmund_energi:<location_id>_energy_cost` (daglige beregnede omkostninger i DKK inkl. abonnementer).

*(Tip: Du kan se de præcise statistik-ID'er for hver lokation under **Download diagnostik**.)*

## Eksempler på automatiseringer

### Start et apparat på dagens billigste tidspunkt

Udløs direkte fra tidspunkt-sensoren `Tidspunkt for laveste pris i dag`:

```yaml
alias: "Start opvaskemaskine ved laveste elpris"
triggers:
  - trigger: time
    at: sensor.hjem_tidspunkt_for_laveste_pris_i_dag
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.dishwasher
```

### Hent hele priskurven for i dag og i morgen (`osmund_energi.get_prices`)

Læs cachelagrede time- eller kvartersintervaller (0 ekstra API-kald når de allerede er cachet) ind i en svarvariabel til planlægning eller notifikationer:

```yaml
action: osmund_energi.get_prices
data:
  day: both
response_variable: osmund_prices
```

## Privatliv

Denne integration indsamler **ingen telemetri, analyse- eller brugsdata** af nogen art. Den kommunikerer udelukkende med Osmund Energis officielle API (`https://api.osmundenergi.dk`) med din personlige API-nøgle, som gemmes lokalt i Home Assistant. Diagnostik og fejlfindingslogs oprettes kun lokalt, når du selv vælger at downloade dem.

## Fjern integrationen

1. Gå til **Indstillinger → Enheder og tjenester → Osmund Energi**.
2. Åbn **⋮**-menuen på integrationsposten, og vælg **Slet** (dette fjerner den gemte API-nøgle, entiteter og eventuelle aktive udløbsadvarsler).
3. *(Valgfrit)* Fjern repositoriet under **Indstillinger → Marketplace** (eller **HACS**), og tilbagekald API-nøglen på [Osmund Energi – Min side](https://osmundenergi.dk/min-side#api).

## Fejlfinding

Hvis noget ikke fungerer som forventet, må du meget gerne oprette en fejlrapport (GitHub Issue) med:

1. **Diagnostik:** **Indstillinger → Enheder og tjenester → Osmund Energi → ⋮ → Download diagnostik** (din API-nøgle fjernes automatisk).
2. **Fejlfindingslog:** Klik på **Aktivér fejlfindingslogning** på Osmund Energi-integrationssiden, genskab problemet eller afvent en opdatering, og klik derefter på **Deaktivér fejlfindingslogning** for at downloade logfilen.

Indsæt **aldrig** din `osm_...` API-nøgle i en fejlrapport eller på et forum.
