"""A Turkish word list for OCR repair (lease and legal vocabulary plus common words), used by tr_repair.

known(word): the word itself, or a listed stem of 4+ letters followed by at most 7 letters of suffix
(sözleşme -> sözleşmesinin). The list only decides between readings of a damaged word; a word that is not in it is
never changed, only reported. Lower case, Turkish letters."""
from __future__ import annotations

WORDS = set("""
acil ad adres adresi aidat aidatı ait akdedilen akdedilmiştir aksi alan alt altında ama amacıyla ana anlaşma
ancak anılır apartman ara arasında aracı arsa artış asgari aslı ay aylık ayrıca ayrılmaz aşınma
bağımsız bakım banka bankası başka başlangıç başlar başvuru bedel bedeli beher belge belgesi belirlenen belirtilen
bent beyan bilgi bina binası bina birlikte birinci bitim bitiminde blok borç borçlar boş bölüm bulunan bulunduğu
bu bunun bütün caddesi cadde cari cinsi
çalışma çerçevesinde çıkış çift çözüm
daire dahil dair damga değer değişiklik deneme depozito devam devir devri devredemez dışında dilekçe doğan doğacak
doğrudan dolayı dönem dönemi dört durum durumunda düzenlenen
ek eki eksiksiz elektrik emlak en erer esas eşya etmek etmiştir eşit
faaliyet faiz faizi fatura fesih feshi fıkra fiili firma
gabin gayrimenkul gecikme gelen gereken gereği gerekli genel gerçek gider giderleri gibi giriş göre görevli
güvence gün günü günlük gününe
hak hakkı haklı hal halinde hâlinde hariç hasar hazırlanan hesabı hesap her herhangi hiçbir hizmet hükümleri hüküm
hukuk hukuka
ıslah
iade ibaret iflas ihlal ihtar ihtilaf ihtiyari ikinci ile ilgili imza imzası imzalanan indirim iş işbu işletme
işyeri işyerinin itibaren itiraz ise isim istanbul izin
kabul kadar kalan kanun kanunu kapsamında karar kat kaydı kayıt kesin kira kiracı kiralayan kiralanan kiraya
kişi kişisel koşul koşulları kullanım kullanma kurum kuruş
madde maddesi mahkeme mahkemeleri mal malik mecburi merkezi merkez mesken mevcut miktar miktarı muacceliyet
mutabakat müddet müddeti mülk mülkiyet müşterek
nakden nakit nitelik noter noterliği nüsha numara numarası
olağan olan olarak olması olup ofis onay ortak ortaklığı otopark oran oranı ödeme ödemesi ödenecek ödenecektir
öncesi önce özel
para parça peşin peşinen protokol protokolü
resmi rücu
saat sahibi saklıdır sanayi satış sayfa sebep sebebiyle sektör sıfır sigorta sokak sona sonra sorumlu sorumluluk
süre süresi sözleşme sözleşmesi sözleşmenin şart şartlar şartları şekli şekilde şerh şirket şirketi şubat
tadilat taahhüt taahhüdü tahliye tahsil talep tam tamamı tamir tanım taraf taraflar tarafından tarafların tarih
tarihi tarihinde tarihli tazminat tebligat tek telefon temerrüt teminat teslim tesisat ticaret tutanak tutar tutarı
tüfe türk türkiye tüm uyarlama uygulanır uyuşmazlık uzatma ücret ücreti üzere üzerinde
vadeli var ve vergi vergisi veya vekil yasağı yasak yatırım yapı yapılan yapılacak yazılı yeni yer yeri yetkili
yıl yılı yıllık yine yükümlü yükümlülük zarar zorunlu
ocak mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık
bir iki üç beş altı yedi sekiz dokuz on yirmi otuz kırk elli altmış yetmiş seksen doksan yüz bin milyon milyar
lira lirası anonim limited dış iç değil kendi diğer daha çok az fazla
""".split())

_STEMS = sorted((w for w in WORDS if len(w) >= 4), key=len, reverse=True)


def known(word: str) -> bool:
    w = word.strip(".,;:()\"'’").lower()
    if w in WORDS:
        return True
    return any(w.startswith(s) and len(w) - len(s) <= 7 for s in _STEMS if s[0] == w[:1])
