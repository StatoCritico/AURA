# Domande aperte – amministrazione (AURA)

1. **Frecce**: la richiesta dice "freccia a sinistra e freccia a destra che spostano l'utente
   rispettivamente dal gruppo visitatori al gruppo selezionato e dal gruppo in cui si trova a
   quello visitatori". Ho seguito la direzione visiva (Visitatori stanno a sinistra, il gruppo
   a destra): **→** sposta da Visitatori al gruppo, **←** riporta in Visitatori. Va invertito?
2. **Chi può entrare con AD/Keycloak**: oggi qualunque account valido del dominio/realm entra
   come Visitatore (vede in consultazione tutte le voci). Serve un filtro (es. solo i membri di
   un gruppo AD/Keycloak "AURA") o Visitatori deve vedere meno voci? Visitatori è bloccato su
   "mostra" per tutte le voci, come richiesto.
3. **Assegnazione automatica**: si vuole che un gruppo AD/Keycloak (claim `groups`) metta
   l'utente direttamente in un gruppo AURA al primo accesso? Oggi no (decide l'admin).
4. **Ruoli interni di partenza** per Amministrativi, RUP, Tecnici, Energia, Provveditore
   (redattore, controllore, ...): ipotesi mia, da confermare o correggere nella scheda Gruppi.
5. **Utenti locali** (password nell'app): restano per chi non ha account di dominio; servono
   ancora?
6. **Keycloak aziendale**: indirizzo del realm, nome del client e dominio definitivo di AURA
   su dati-tec (per la redirect URI) – da chiedere agli amministratori.
7. **Percorsi**: dove è montata la condivisione CONTRATTI su dati-tec (predefinito
   `/mnt/CONTRATTI`) e i nomi reali delle sottocartelle esistenti.
8. **CSV strutture**: gli orari di apertura non sono nel CSV (struttura a fasce); servono?
