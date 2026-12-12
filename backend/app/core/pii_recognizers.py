import re

from presidio_analyzer import AnalysisExplanation, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpArtifacts

_KTP_SUBTYPE_BY_PATTERN: dict[str, str] = {
    "ktp_name": "ID_NAME",
    "ktp_dob": "ID_DOB",
    "ktp_alamat": "ID_ADDRESS",
    "ktp_rtrw": "ID_ADDRESS",
    "ktp_keldesa": "ID_ADDRESS",
    "ktp_kecamatan": "ID_ADDRESS",
}

_LABEL_ONLY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*N[I1l]K\s*[:;=\-]?\s*$", re.IGNORECASE), "ID_NIK"),
    (re.compile(r"^\s*NPWP(?:\s*(?:15|16))?\s*[:;=\-]?\s*$", re.IGNORECASE), "ID_NPWP"),
    (
        re.compile(
            r"^\s*N[a4](?:m|rn|in|nn)[a4o](?!\s+(?:Barang|Produk|Item|Jasa|Bank|Toko|PT|CV)\b)\s*[:;=\-]?\s*$",
            re.IGNORECASE,
        ),
        "ID_NAME",
    ),
    (
        re.compile(
            r"^\s*(?:T[e3](?:m|rn|in)p[a4]t\s*[/\\|,\-]?\s*(?:T[gq9][l1i]\.?\s*)?L[a4]h[i1l]r|T[gq9][l1i]\.?\s*L[a4]h[i1l]r|TTL)\s*[:;=\-]?\s*$",
            re.IGNORECASE,
        ),
        "ID_DOB",
    ),
    (
        re.compile(
            r"^\s*(?:[A4][l1i][a4](?:m|rn|in)[a4]t|R[T7]\s*[/\\|\-]\s*R[WV](?:V)?|K[e3](?:[l1i](?:urahan|\s*[/\\|\-]?\s*D[e3]s[a4])|V\s*D[e3]s[a4])|K[e3]c(?:[a4](?:m|rn|in)[a4]t[a4]n|\.))\s*[:;=\-]?\s*$",
            re.IGNORECASE,
        ),
        "ID_ADDRESS",
    ),
)

_LABEL_PREFIX_RE = re.compile(
    r"^\s*(?:N[I1l]K|NPWP|N[a4](?:m|rn|in|nn)[a4o]|T[e3](?:m|rn|in)p[a4]t\s*[/\\|,\-]?\s*(?:T[gq9][l1i]\.?\s*)?L[a4]h[i1l]r|T[gq9][l1i]\.?\s*L[a4]h[i1l]r|TTL|[A4][l1i][a4](?:m|rn|in)[a4]t|R[T7]\s*[/\\|\-]\s*R[WV](?:V)?|K[e3](?:[l1i](?:urahan|\s*[/\\|\-]?\s*D[e3]s[a4])|V\s*D[e3]s[a4])|K[e3]c(?:[a4](?:m|rn|in)[a4]t[a4]n|\.))\b",
    re.IGNORECASE,
)

DOCUMENT_LABEL_ALLOWLIST: frozenset[str] = frozenset(
    {
        "nik",
        "npwp",
        "nama",
        "narna",
        "alamat",
        "alarnat",
        "kecamatan",
        "kecarnatan",
        "kelurahan",
        "kel/desa",
        "rt/rw",
        "tempat/tgl lahir",
        "ternpat/tgl lahir",
        "tgl lahir",
        "ttl",
        "jenis kelamin",
        "agama",
        "status perkawinan",
        "pekerjaan",
        "kewarganegaraan",
        "berlaku hingga",
        "gol darah",
        "faktur pajak",
        "harga jual",
        "grand total",
        "subtotal",
        "diskon",
        "dpp",
        "ppn",
    }
)


class GroupPatternRecognizer(PatternRecognizer):
    """PatternRecognizer that emits the span of the named 'value' regex group when present."""

    def __init__(
        self,
        supported_entity: str,
        patterns: list[Pattern],
        context: list[str] | None = None,
        pattern_subtypes: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            supported_entity=supported_entity,
            patterns=patterns,
            context=context,
            supported_language="en",
        )
        self._pattern_subtypes = pattern_subtypes or {}

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: NlpArtifacts | None = None,
        regex_flags: int | None = None,
    ) -> list[RecognizerResult]:
        if entities and self.supported_entities[0] not in entities:
            return []

        results: list[RecognizerResult] = []
        for pattern in self.patterns:
            flags = regex_flags if regex_flags is not None else 0
            for match in re.finditer(pattern.regex, text, flags):
                if "value" in match.groupdict():
                    start, end = match.start("value"), match.end("value")
                else:
                    start, end = match.start(), match.end()
                if start >= end:
                    continue

                meta: dict[str, str] = {"pattern_name": pattern.name}
                if pattern.name in self._pattern_subtypes:
                    meta["subtype"] = self._pattern_subtypes[pattern.name]

                results.append(
                    RecognizerResult(
                        entity_type=self.supported_entities[0],
                        start=start,
                        end=end,
                        score=pattern.score,
                        analysis_explanation=AnalysisExplanation(
                            recognizer=self.name,
                            original_score=pattern.score,
                            pattern_name=pattern.name,
                            pattern=pattern.regex,
                        ),
                        recognition_metadata=meta,
                    )
                )
        return results


def match_ktp_label_only(line_text: str) -> str | None:
    for pattern, subtype in _LABEL_ONLY_PATTERNS:
        if pattern.match(line_text):
            return subtype
    return None


def has_ktp_label_prefix(line_text: str) -> bool:
    return bool(_LABEL_PREFIX_RE.match(line_text))


def build_indonesian_recognizers() -> list[PatternRecognizer]:
    nik_recognizer = GroupPatternRecognizer(
        supported_entity="ID_NIK",
        patterns=[
            Pattern(
                name="nik_labelled",
                regex=r"(?i)\bN[I1l]K\s*[:;=\-]?\s*(?P<value>\d{16})(?!\d)",
                score=0.95,
            ),
            Pattern(
                name="nik_bare_16",
                regex=r"(?<!\d)(?P<value>\d{16})(?!\d)",
                score=0.75,
            ),
        ],
        context=["nik", "ktp", "kependudukan", "induk"],
    )

    npwp_recognizer = GroupPatternRecognizer(
        supported_entity="ID_NPWP",
        patterns=[
            Pattern(
                name="npwp_15_formatted",
                regex=r"(?<!\d)(?P<value>\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3})(?!\d)",
                score=0.95,
            ),
            Pattern(
                name="npwp_labelled",
                regex=r"(?i)\bNPWP(?:\s*(?:15|16))?\s*[:;=\-]?\s*(?P<value>\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}|\d{4}[\s.\-]?\d{4}[\s.\-]?\d{4}[\s.\-]?\d{4}|\d{15,16})(?!\d)",
                score=0.95,
            ),
        ],
        context=["npwp", "pajak", "wajib pajak", "faktur", "pkp", "coretax"],
    )

    phone_recognizer = GroupPatternRecognizer(
        supported_entity="ID_PHONE",
        patterns=[
            Pattern(
                name="id_phone",
                regex=r"(?<!\d)(?P<value>(?:\+62|62)[\s\-]?8\d(?:[\s\-]?\d){7,11}|08\d(?:[\s\-]?\d){7,11})(?!\d)",
                score=0.90,
            ),
        ],
        context=["telp", "telepon", "hp", "wa", "whatsapp", "hubungi", "kontak"],
    )

    ktp_labelled_recognizer = GroupPatternRecognizer(
        supported_entity="ID_KTP_LABELLED_PII",
        patterns=[
            Pattern(
                name="ktp_name",
                regex=r"(?im)^\s*N[a4](?:m|rn|in|nn)[a4o](?!\s+(?:Barang|Produk|Item|Jasa|Bank|Toko|PT|CV)\b)(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
            Pattern(
                name="ktp_dob",
                regex=r"(?im)^\s*(?:T[e3](?:m|rn|in)p[a4]t\s*[/\\|,\-]?\s*(?:T[gq9][l1i]\.?\s*)?L[a4]h[i1l]r|T[gq9][l1i]\.?\s*L[a4]h[i1l]r|TTL)(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
            Pattern(
                name="ktp_alamat",
                regex=r"(?im)^\s*[A4][l1i][a4](?:m|rn|in)[a4]t(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
            Pattern(
                name="ktp_rtrw",
                regex=r"(?im)^\s*R[T7]\s*[/\\|\-]\s*R[WV](?:V)?(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
            Pattern(
                name="ktp_keldesa",
                regex=r"(?im)^\s*K[e3](?:[l1i](?:urahan|\s*[/\\|\-]?\s*D[e3]s[a4])|V\s*D[e3]s[a4])(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
            Pattern(
                name="ktp_kecamatan",
                regex=r"(?im)^\s*K[e3]c(?:[a4](?:m|rn|in)[a4]t[a4]n|\.)(?:\s*[:;=\-]\s*|\s+)(?P<value>[^\n]*[A-Za-z0-9][^\n]*?)\s*$",
                score=0.92,
            ),
        ],
        pattern_subtypes=_KTP_SUBTYPE_BY_PATTERN,
    )

    return [
        nik_recognizer,
        npwp_recognizer,
        phone_recognizer,
        ktp_labelled_recognizer,
    ]
