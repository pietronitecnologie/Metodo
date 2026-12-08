"""Il prezzo delle righe d'ordine lo vede solo chi ha il permesso «Vedere i prezzi delle righe»."""

from metodo.core.permessi import F, permessi_di

COLONNA = '<th class="text-end">Prezzo</th>'


def test_colonna_prezzo_solo_con_il_permesso(client, ordine, operatore):
    client.force_login(operatore)
    html = client.get(f"/ordini/{ordine.pk}/").content.decode()
    assert COLONNA not in html and "2,5000" not in html and "2.5000" not in html
    operatore.user_permissions.add(*permessi_di([F.ORDINI_PREZZI]))
    html = client.get(f"/ordini/{ordine.pk}/").content.decode()
    assert COLONNA in html and ("2,5000" in html or "2.5000" in html)
