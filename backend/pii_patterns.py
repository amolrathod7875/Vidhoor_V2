"""Local detection rules for Indian identifiers, names and addresses.

Rules run on a length-preserving normalisation, so spans index the original text.
"""

from __future__ import annotations

import re
from typing import Iterator, NamedTuple


class Span(NamedTuple):
    start: int
    end: int
    entity_type: str


_NORMALISE = str.maketrans(
    {chr(0x0966 + digit): str(digit) for digit in range(10)}
    | {char: "-" for char in "\u2010\u2011\u2012\u2013\u2014\u2212"}
    | {char: " " for char in "\u00a0\u2007\u2009\u200b\u202f"}
)

# Devanagari letters and vowel signs, without danda punctuation or digits. Python's
# \b treats vowel signs as word boundaries, so these rules use explicit lookarounds.
_D = "\u0900-\u0963\u0970-\u097f"
_DW = rf"[{_D}]+"
_STATES = (
    "AN|AP|AR|AS|BR|CG|CH|DD|DL|DN|GA|GJ|HP|HR|JH|JK|KA|KL|LA|LD|MH|ML|MN|MP|MZ|NL|"
    "OD|OR|PB|PY|RJ|SK|TG|TN|TR|TS|UA|UK|UP|WB"
)
_MONTH = "(?!(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?![a-z]))"
_ACCOUNT_LABEL = (
    r"(?:\b(?:bank\s+account|account|acct|a/c|ac)\b(?:\s*(?:number|num|no)\b\.?)?"
    rf"|(?:बँक|बैंक)?\s*(?:खाता|खाते)(?:\s*(?:संख्या|नंबर|क्रमांक|क्र\.?))?)"
)

# Formats specific enough to remove from any outbound payload, whatever its source.
DIRECT_IDENTIFIERS: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern))
    for name, pattern in (
        ("EMAIL_ADDRESS", r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*\.[a-zA-Z]{2,}"),
        ("UPI_ID", r"(?<![\w.@])[a-zA-Z0-9][\w.\-]{1,}@[a-zA-Z]{2,}(?![\w@]|\.[a-zA-Z])"),
        (
            "PHONE_NUMBER",
            r"(?<![\w/])(?:\(?(?:\+|00)?91\)?[-. ]{0,2}|0[-. ]?)?(?=[6-9])"
            r"(?:\d{10}|\d{5}[-. ]\d{5}|\d{4}[-. ]\d{6}|\d{3}[-. ]\d{3}[-. ]\d{4}"
            r"|\d{4}[-. ]\d{3}[-. ]\d{3}|\d{2}[-. ]\d{4}[-. ]\d{4})(?!\w)",
        ),
        ("PHONE_NUMBER", r"(?<![\w/])(?:\+91[- ]?|\(?0)\d{2,4}\)?[- ]\d{6,8}(?![\w/])"),
        ("IN_AADHAAR", r"(?<!\w)\d{4}[\s\-]{0,3}\d{4}[\s\-]{0,3}\d{4}(?:[\s\-]{0,3}\d{4})?(?!\w)"),
        ("IN_PAN", r"(?<![A-Za-z0-9])(?:[A-Z]{5}[ \-]?\d{4}[ \-]?[A-Z]|[A-Za-z]{5}\d{4}[A-Za-z])(?![A-Za-z0-9])"),
        ("GSTIN", r"(?i)(?<![a-z0-9])\d{2}[a-z]{5}\d{4}[a-z][a-z0-9]z[a-z0-9](?![a-z0-9])"),
        (
            "VEHICLE_NUMBER",
            rf"(?i)(?<![a-z0-9])(?:{_STATES})[\s\-.]{{0,2}}\d{{1,2}}[\s\-.]{{0,2}}{_MONTH}[a-z]{{1,3}}[\s\-.]{{0,2}}\d{{4}}(?![a-z0-9])",
        ),
        ("VEHICLE_NUMBER", r"(?i)(?<![a-z0-9])\d{2}[ \-]?bh[ \-]?\d{4}[ \-]?[a-z]{1,2}(?![a-z0-9])"),
        ("DRIVING_LICENCE", rf"(?i)(?<![a-z0-9])(?:{_STATES})[ \-]?\d{{2}}[ \-/]?(?:19|20)\d{{2}}[ \-/]?\d{{7}}(?![a-z0-9])"),
        ("IFSC", r"(?i)(?<![a-z0-9])[a-z]{4}0(?=[a-z0-9]*\d)[a-z0-9]{6}(?![a-z0-9])"),
        ("VOTER_ID", r"(?<![A-Za-z0-9])[A-Z]{3}\d{7}(?![A-Za-z0-9])"),
        ("PASSPORT", r"(?<![A-Za-z0-9])[A-PR-WY][ ]?\d{7}(?![A-Za-z0-9])"),
        ("BANK_ACCOUNT", rf"(?i){_ACCOUNT_LABEL}\s*(?:is|है|आहे)?\s*[:#\-]?\s*(?P<value>\d(?:[ \-]?\d){{8,17}})(?!\d)"),
        ("BANK_ACCOUNT", r"(?<![\w.])\d{11,18}(?!\w)"),
    )
]

# Words that show a capitalised phrase is legal or administrative, not a name.
_NOT_A_NAME = frozenset(
    """
    a about above accused act acts additional adhiniyam affidavit after against age aged all also am an and annexure anticipatory any
    appeal appeals appellate applicant application are arbitration article articles as assistant at authority bail bank
    before bench bharatiya bill bns bnss bombay bsa but by can case cases central charge cheque chief child children circle civil
    clause code commission commissioner company compensation complainant complaint compromise constable constitution consumer
    contract copyright corporation could council court courts crime criminal custody cyber data date death deed
    defamation defence delhi department deputy details did digital directive district divorce do does document documents domestic
    dowry draft duties duty education election employment equal equality evidence examination explain explanation father fir first
    flat for format forum found freedom from fundamental general give given government governor grounds guardians guidelines had harassment has have he help
    her here hero high him hindu his hostile how husband i if in income india indian information injunction inspector
    instruments insurance intellectual interim investigation ipc is issue it its judge judgment judicial judiciary jurisdiction
    justice juvenile know known labour land latest law laws legal liability liberty life limitation list local magistrate
    maharashtra maintenance marriage may me memorandum metropolitan military ministry mobile motor mother mumbai murder muslim my nagarik
    name national negotiable new nigadi nil no not notice nyaya number occupation of offence offences office officer on
    or order orders ordinance other our parliament part partnership patent penal penalty person personal persons petition petitioner place
    plaintiff please police policy possession power powers practice preamble president prevention prime principal principles privacy procedure
    proceedings property prosecution protection provision provisions public punishment pune quashing rape recent recovery
    registrar registration relationship regular remand rent report republic respondent right rights road rule rules sakshya sale sanhita schedule
    scheme second secretary section sections security senior service sessions settlement sexual shall she should show signature
    social special specific splendor state statement states station status statute sub sub-inspector succession suit summary
    summon summons supreme suraksha tax tell tenancy test that the their them there these they third this those to today trade
    trademark traffic transfer trial tribunal type under union unknown unlawful us vehicle versus victim violence void warrant was we welfare
    were what when where which who whom whose why wife will with witness women workplace would writ written yes you
    your theft aadhaar address complainants information january february march april june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday advocate residing resident son daughter
    abduction absconding acid affirmation alibi arrested assault attack attempt bailable bona breach caveat certiorari cheating cognisable cognizable
    compoundable conspiracy corpus culpable declaration decree defective delay double driving drunk dying eviction ex extortion fide filed fled forgery
    fraud goods grievous gang habeas homicide hurt imprisonment intention jeopardy judicata kidnapping locus lynching mala mandamus mens mob motu negligence
    non nuisance obscenity offer online parte plea present private quo rash rea recorded registered remedies res reus rigorous robbery salary self sedition
    simple solemn stalking standi stated stay suicide suo trespass unpaid wages warranto wrongful actus
    """.split()
)

# Words that carry no legal meaning. Capitalised words beside them still form a phrase.
_FUNCTION_WORDS = frozenset(
    """
    a an and as at but by from he her here him his how i if in it its me my of on or our she that the their them then there these they this those to
    was we were when where which who whom whose with you your after before about against had has have is are also later yesterday today
    monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
    """.split()
)

# Common given names and surnames with no ordinary or legal English meaning.
_NAMES = frozenset(
    """
    aarav aarti abhay abhijeet abhishek aditi aditya agarwal aggarwal ahmed ajay akash akhilesh akshay alok aman amit amita amol amrita anand anil
    anita anjali ankit ankita ansari anuj anupam anuradha aparna arjun arun aruna arvind asha ashish ashok ashwini atul avinash ayesha
    babita balakrishnan banerjee banu bhagat bhagwat bhandari bharti bhaskar bhavana bhosale bhosle bose chakraborty chatterjee chaudhari chaudhary
    chauhan chavan chopra choudhary dattatray deepa deepak deepika desai deshmukh deshpande devendra dhananjay dhawan dhruv dilip dinesh divya
    dubey dutta farhan farida fatima gaikwad ganesh ganguly garg gaurav gavaskar gawande geeta ghosh girish gokhale gopal gore govind gowda gupta
    hanumant harish harsh hemant hitesh hussain imran iyengar iyer jadhav jagdish jagtap jaya jayesh jitendra joshi jyoti kadam kale kamble kamlesh kapoor
    karan karthik kaur kavita khanna kiran kishore krishnan kulkarni kumar kumari kunal lakshmi lata laxman laxmi madhav madhuri mahesh malhotra
    manish manisha manoj mathur meena meenakshi meera mehta menon mishra mohammad mohammed mohan mohit mohite more mukesh mukherjee murthy nair
    namrata nanda narayan narendra naresh naveen neelam neha nidhi nikhil nilesh nisha nitin omkar padma pallavi pankaj parvati patel patil pawar
    pooja prabhakar pradeep prakash pramod pranav prasad prashant pratap pratibha praveen preeti priya priyanka pushpa radha raghav rahul
    rajan rajendra rajesh rajiv raju rakesh ramchandra ramesh rao rashmi ravindra reddy rekha renuka rohan rohit roshan ruchi rupali sachin sadashiv
    sagar salunkhe sameer sandeep sangeeta sanjay sanjeev santosh sarita satish saurabh savita sawant saxena seema shaikh shailesh shalini shankar
    sharma shashank sheetal shinde shivaji shreya shrivastava shruti shubham shweta siddharth singh sinha smita sneha sonali srinivasan srivastava subhash
    subramaniam sudhir sulochana suman sunil sunita suraj surekha suresh sushil sushma swapnil swati tanvi tejas thakur tiwari trivedi uday ujjwala umesh
    usha vaishali vandana varsha venkatesh verma vibhav vidya vijay vijaya vikas vikram vilas vinayak vinod vipul vishal vishnu vitthal vivek yadav
    yashwant yogesh zainab
    """.split()
) - {"bank", "more", "kale", "gore"}

_DEV_NAMES = "|".join(
    sorted(
        """
        पाटील पाटिल शर्मा सिंह कुमार कुमारी देशमुख जोशी कुलकर्णी पवार शिंदे जाधव चव्हाण गायकवाड भोसले मोरे कदम यादव गुप्ता वर्मा मिश्रा
        तिवारी देशपांडे कांबळे साळुंखे सावंत शेख अन्सारी खान रमेश सुरेश महेश गणेश राजेश दिनेश संतोष सचिन विनायक विठ्ठल अनिल सुनील सुनीता
        अनिता कविता सविता संगीता प्रकाश विजय संजय अजय अशोक दीपक राहुल रोहित अमित प्रिया पूजा नेहा आशा उषा मीना लक्ष्मी शंकर
        """.split(),
        key=len,
        reverse=True,
    )
)
_DEV_NOT_NAME = frozenset(
    "आणि व तसेच और या एवं तथा हे ही हा की कि ने यांनी यांचे यांच्या यांना यांची याने तिने त्यांनी विरुद्ध माझे मेरा मेरी माझा माझी आपले नाव नाम श्री श्रीमती कुमारी "
    "आरोपी फिर्यादी साक्षीदार अभियुक्त पीडित पीड़ित तक्रारदार है आहे हैं का के को से में पर रा राहणार निवासी वय मुलगा मुलगी पुत्र पुत्री पत्नी".split()
)

_WORD = r"(?:[A-Z]\.|[A-Z][a-z]+(?:['\-][A-Z]?[a-z]+)?|[A-Z]{2,})"
_ANYWORD = r"[A-Za-z][A-Za-z.'\-]*"
_GAP = r"[ \t]+"
_ROLE = (
    "accused|complainant|informant|victim|witness|deceased|petitioner|respondent|applicant|plaintiff|defendant|"
    "wife|husband|son|daughter|father|mother|brother|sister|advocate|inspector|constable|friend|neighbour|neighbor|"
    "client|landlord|tenant|employer|employee"
)
_DEV_LABEL = (
    "(?:पूर्ण[ ]+)?नाव|(?:पूरा[ ]+)?नाम|फिर्यादी|तक्रारदार|शिकायतकर्ता|आरोपी|अभियुक्त|पीड़ित|पीडित|साक्षीदार|गवाह|पिता|पति|पती|वडील"
)

_LABELLED_NAMES = [
    # "Name: RAMESH", "Accused - ramesh vitthal patil"
    re.compile(
        rf"(?im)(?<![a-z])(?:(?:{_ROLE}|full|father'?s|mother'?s|husband'?s)[ \t]+)?(?:name|{_ROLE})"
        rf"(?:[ \t]*(?:no\.?)?[ \t]*\d{{1,2}})?[ \t]*(?::|-(?=[ \t]))[ \t]*(?P<value>(?:{_ANYWORD}{_GAP}){{0,4}}{_ANYWORD})"
    ),
    re.compile(rf"(?i)\b(?:my|his|her|whose|the)[ \t]+name[ \t]+is[ \t]+(?P<value>(?:{_ANYWORD}{_GAP}){{0,2}}{_ANYWORD})"),
    re.compile(rf"(?i)(?<![a-z])(?:s/o|d/o|w/o|c/o|son of|daughter of|wife of|alias)\.?[ \t]*:?[ \t]*(?P<value>(?:{_ANYWORD}{_GAP}){{0,3}}{_ANYWORD})"),
    re.compile(rf"(?<![A-Za-z])(?i:{_ROLE})(?:[ \t]+(?i:no)?\.?[ \t]*\d{{1,2}})?,?{_GAP}(?P<value>(?:{_WORD}{_GAP}){{0,4}}{_WORD})"),
    re.compile(
        rf"(?<![A-Za-z])(?:(?i:shri|sri|smt|shrimati|kumari|mr|mrs|dr|adv|prof)\.?|(?:Ms|MS|Miss|MISS|Sh|SH|Kum|KUM)\.?){_GAP}"
        rf"(?P<value>(?:{_WORD}|[a-z]+)(?:{_GAP}{_WORD}){{0,4}})"
    ),
]
_DEV_LABELLED_NAMES = [
    re.compile(rf"(?<![{_D}])(?:{_DEV_LABEL})[ \t]*[:\-][ \t]*(?P<value>(?:{_DW}{_GAP}){{0,3}}{_DW})"),
    re.compile(rf"(?<![{_D}])(?:नाम|नाव){_GAP}(?P<value>(?:{_DW}{_GAP}){{0,3}}?{_DW}){_GAP}(?:है|आहे|हे|था|थी|होते)(?![{_D}])"),
    re.compile(
        rf"(?<![{_D}])(?:श्रीमती|श्री|कुमारी|कु|सौ|डॉ|ॲड|अॅड|एड)\.?[ \t]*(?<=[ .\t])(?P<value>(?:{_DW}{_GAP}){{0,3}}{_DW})"
    ),
    re.compile(rf"(?<![{_D}])(?P<value>(?:{_DW}{_GAP}){{0,2}}(?:{_DEV_NAMES})[{_D}]*(?:{_GAP}(?:{_DEV_NAMES})[{_D}]*)*)"),
]
_CAPITALISED_RUN = re.compile(rf"(?<![A-Za-z]){_WORD}(?:{_GAP}{_WORD})*(?![A-Za-z])")
_LATIN_WORD = re.compile(r"(?<![A-Za-z@.])[A-Za-z]+(?![A-Za-z@])")

_CONTEXTUAL = [
    (
        "REFERENCE_NUMBER",
        re.compile(
            r"(?i)(?:(?<![a-z])(?:f\.?i\.?r\.?|c\.?r\.?|crime|complaint|g\.?d\.?)[ \t]*(?:registration[ \t]*)?(?:number|num|no)\b\.?"
            r"|(?:एफ\.?आय\.?आर\.?|एफ\.?आई\.?आर\.?|गुन्हा|प्रथम माहिती अहवाल)[ \t]*(?:रजि\.?[ \t]*)?(?:क्रमांक|क्र\.?|संख्या|नंबर|नं\.?))"
            r"[ \t]*[:.\-]?[ \t]*(?P<value>(?:[A-Z]{1,4}[ \-/]{0,2})?\d+(?:[ \t]*[/\-][ \t]*\d+)*)"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            rf"(?im)(?:(?<![a-z])(?:(?:residential|permanent|present)[ \t]+)?address(?:[ \t]+is)?[ \t]*[:\-]|(?<![a-z])(?:residing at|resident of|r/o|r/at)[ \t]*:?"
            rf"|(?<![{_D}])(?:पत्ता|पता)[ \t]*[:\-]|(?<![{_D}])(?:राहणार|रा\.|निवासी)[ \t]*[:\-]?)[ \t]*"
            r"(?P<value>(?:(?:No|Nr|Opp|St|Rd|Bldg|Apt|Dist|Tal|क्र|नं|ता|जि)\.|[^\n.;।]){4,200})"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            r"(?i)(?<![a-z])(?:flat|house|plot|shop|door|room|survey|bungalow|h\.?[ ]?no|फ्लॅट|घर|प्लॉट)[ \t]*(?:number|no|क्र|नं)?\.?[ \t]*[:\-]?[ \t]*"
            r"[a-z]?[\-/]?\d+[a-z]?(?:[/\-]\d+)?(?:[ \t]*,[ \t]*[^\n,.;]{1,40}){1,7}"
        ),
    ),
    ("ADDRESS", re.compile(rf"(?i)(?:(?:\bpin(?:[ \t]*code)?|पिन(?:[ ]*कोड)?)[ \t]*[:\-]?[ \t]*|(?<=[a-z{_D}])[ \t]*-[ \t]*)(?P<value>[1-8]\d{{2}} ?\d{{3}})(?!\d)")),
]


def normalise(text: str) -> str:
    return text.translate(_NORMALISE)


def direct_spans(text: str) -> Iterator[Span]:
    clean = normalise(text)
    for entity_type, pattern in DIRECT_IDENTIFIERS:
        for match in pattern.finditer(clean):
            group = "value" if "value" in pattern.groupindex else 0
            yield Span(match.start(group), match.end(group), entity_type)


def trim_name(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Drop non-name words from both ends. Return None when nothing remains."""
    words = [(start + item.start(), start + item.end()) for item in re.finditer(r"\S+", text[start:end])]

    def ordinary(span: tuple[int, int]) -> bool:
        word = text[span[0] : span[1]].strip(".,:'-")
        return not word or word.casefold() in _NOT_A_NAME or word in _DEV_NOT_NAME

    while words and ordinary(words[0]):
        words.pop(0)
    for index, word in enumerate(words):
        if ordinary(word):
            words = words[:index]
            break
    if not words:
        return None
    return words[0][0], words[-1][1]


def is_known_name(word: str) -> bool:
    return word.casefold() in _NAMES


def is_name_phrase(text: str) -> bool:
    """Accept capitalised phrases made only of plausible name words."""
    words = [word.strip(".'-") for word in text.split()]
    if not words or any(not word.isalpha() or word.casefold() in _NOT_A_NAME for word in words):
        return False
    if any(is_known_name(word) for word in words):
        return True
    return 2 <= len(words) <= 4 and words[-1].istitle() and len(words[-1]) > 1 and all(
        word.istitle() for word in words
    )


def name_spans(text: str) -> Iterator[Span]:
    for pattern in (*_LABELLED_NAMES, *_DEV_LABELLED_NAMES):
        for match in pattern.finditer(text):
            span = trim_name(text, *match.span("value"))
            if span:
                yield Span(*span, "PERSON")

    for match in _CAPITALISED_RUN.finditer(text):
        # Split around ordinary words so "Accused Ramesh Patil" keeps the name.
        run: list[re.Match[str]] = []
        words = list(re.finditer(r"\S+", match.group()))
        def plain(item: re.Match[str]) -> str:
            return item.group().strip(".'-")

        ordinary = {plain(item).casefold() for item in words} & _NOT_A_NAME
        # A legal word anywhere in the run makes an unfamiliar phrase a likely legal term.
        open_run = ordinary <= _FUNCTION_WORDS
        for word in [*words, None]:
            if word and plain(word).casefold() not in _NOT_A_NAME:
                run.append(word)
                continue
            phrase = " ".join(plain(item) for item in run)
            if run and (any(is_known_name(plain(item)) for item in run) or (open_run and is_name_phrase(phrase))):
                yield Span(match.start() + run[0].start(), match.start() + run[-1].end(), "PERSON")
            run = []

    previous: Span | None = None
    for match in _LATIN_WORD.finditer(text):
        if not is_known_name(match.group()):
            continue
        adjacent = previous and not text[previous.end : match.start()].strip(" \t")
        previous = Span(previous.start if adjacent else match.start(), match.end(), "PERSON")
        yield previous


def recase_capitals(text: str) -> str:
    """Capitalise runs of ALL-CAPS words so name recognition works on them."""
    return re.sub(
        r"(?<![A-Za-z])[A-Z]{3,}(?:[ \t]+[A-Z]{3,})+(?![A-Za-z])",
        lambda run: re.sub(r"[A-Z]+", lambda word: word.group().capitalize(), run.group()),
        text,
    )


def contextual_spans(text: str) -> Iterator[Span]:
    clean = normalise(text)
    for entity_type, pattern in _CONTEXTUAL:
        for match in pattern.finditer(clean):
            start, end = match.span("value" if "value" in pattern.groupindex else 0)
            end = start + len(clean[start:end].rstrip(" ,-"))
            if end > start:
                yield Span(start, end, entity_type)


def repeated_name_spans(text: str, names: list[str]) -> Iterator[Span]:
    """Find later mentions of names already identified in this request."""
    for name in names:
        parts = [name] + [word.strip(".,'-") for word in name.split()]
        for part in dict.fromkeys(parts):
            if part.casefold() in _NOT_A_NAME or part in _DEV_NOT_NAME or len(part) < 3:
                continue
            if re.search(rf"[{_D}]", part):
                suffix = rf"[{_D}]*" if len(part) >= 4 else rf"(?![{_D}])"
                pattern = re.compile(rf"(?<![{_D}]){re.escape(part)}{suffix}")
            else:
                pattern = re.compile(rf"(?<![A-Za-z]){re.escape(part)}(?![A-Za-z])", re.IGNORECASE)
            for match in pattern.finditer(text):
                # An unfamiliar lower-case word may be ordinary vocabulary.
                if match.group().islower() and part is not name and not is_known_name(part):
                    continue
                yield Span(*match.span(), "PERSON")


_PRIORITY = {name: rank for rank, name in enumerate((
    "ADDRESS", "EMAIL_ADDRESS", "GSTIN", "DRIVING_LICENCE", "VEHICLE_NUMBER", "IN_PAN", "REFERENCE_NUMBER", "BANK_ACCOUNT",
    "IN_AADHAAR", "PHONE_NUMBER", "VOTER_ID", "PASSPORT", "IFSC", "UPI_ID", "PERSON",
))}


def merge_spans(spans: list[Span]) -> list[Span]:
    """Union overlapping spans so no fragment of an identifier is left visible."""
    merged: list[Span] = []
    for span in sorted(spans, key=lambda item: (item.start, -item.end)):
        if merged and span.start < merged[-1].end:
            previous = merged[-1]
            kind = min(previous.entity_type, span.entity_type, key=_PRIORITY.__getitem__)
            merged[-1] = Span(previous.start, max(previous.end, span.end), kind)
        else:
            merged.append(span)
    return merged
