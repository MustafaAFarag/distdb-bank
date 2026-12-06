"""Egyptian Arabic version of the guide (right-to-left). Same data, same charts
and code as build.py; only the words change. Called by build.py."""


def page_ar(g):
    globals().update(g)  # data, svg helpers and snippets from build.py

    def mono(s):
        return f'<span class="mono" dir="ltr">{s}</span>'

    notes_a = notes([
        (f"{L_dsn0 + 1}", "بنلخبط ترتيب التلات هوستس مع كل connection جديد: psycopg بياخد أول واحد شغال، فالنود الواقعة بتتعدّى والاتصالات بتتوزع بالتساوي."),
        (f"{L_retryable}", "إيه اللي يستاهل نعيد عشانه: 40001 (تعارض serialization)، وأخطاء الاتصال لما نود تموت."),
        (f"{L_with}", "المحاولة الواحدة = connection جديد وترانزاكشن كاملة، وبتعمل commit لما البلوك يخلص."),
        (f"{L_node}", "بنقرا مين النود اللي نفذت، على نفس الـ connection: ده الـ header اللي اسمه X-Serving-Node."),
        (f"{L_except}–{L_sleep}", "لو الخطأ ينفع نعيد عشانه: نستنى (50ms وبتتضاعف لحد 2s بعشوائية) ونعيد كله، لحد 10 مرات. أي خطأ تاني بيروح للكلاينت على طول."),
    ])
    notes_b = notes([
        (f"main.py {m_req}", "مفيش كي يبقى مفيش تحويل: الـ API بيرفضه بـ 400، فأي تحويل آمن إنه يتبعت تاني."),
        (f"{L_seen}", f"خطوة 1: الكي متسجل قبل كده؟ رجّع التحويل ده (409 لو البيانات مختلفة، سطر {L_conflict})."),
        (f"{L_lock}", "خطوة 2: اقفل الحسابين بترتيب الـ id، عشان تحويلين بين نفس الحسابين ما يعملوش deadlock."),
        (f"{L_ins}", f"خطوة 3: سجّله. سطر {s_key} في schema.sql بيخلّي الكي UNIQUE، فالنسخة اللي بتسابقه مش بتتسجل (سطر {L_race}) ومفيش فلوس بتتحرك."),
        (f"{L_move}", "خطوة 4: حرّك الفلوس. الأربع خطوات ترانزاكشن واحدة: يا كله يا مفيش."),
    ])

    rows = "".join(
        f"<tr><td>{lab}</td><td class='num'>{phases[k][0]}</td><td class='num'>{phases[k][1]}</td>"
        f"<td class='num' dir='ltr'>{phases[k][2].get(1, 0)} · {phases[k][2].get(2, 0)} · {phases[k][2].get(3, 0)}</td></tr>"
        for k, lab in (("all_up", "كله شغال"), ("node1_down", "نود 1 واقعة"), ("rejoined", "نود 1 رجعت")))

    rp_t = replay.group(1) if replay else "4.0"
    rp_n = replay.group(2) if replay else "3"
    down = phases["node1_down"]

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>بنك موزّع على CockroachDB: بيشتغل إزاي</title>
<link rel="stylesheet" href="guide.css">
<style>{css_fonts}</style>
</head><body class="ar">

<section class="page cover">
  <header class="mast">
    <span>نظم قواعد البيانات الموزعة · خريف 2026 · جامعة الإسكندرية، كلية الحاسبات وعلوم البيانات</span>
    <span class="mono" dir="ltr">github.com/MustafaAFarag/distdb-bank</span>
  </header>
  <h1>بنك حساباته<br>مظبوطة حتى<br>لو نود وقعت.</h1>
  <p class="lede">API لتحويل الفلوس شغال على كلاستر CockroachDB من 3 نودز. بيعيد المحاولة لو حصل تعارض،
  عمره ما بينفّذ نفس التحويل مرتين، وبيفضل شغال لو نود اتقفلت فجأة.</p>
  <div dir="ltr">{cluster_svg()}</div>
  <p class="caption">كل نود شايلة نسخة من كل رينج في داتا البنك. المربع المليان معناه إن النود دي هي الليدر
  للرينج ده: هي اللي بترد على القراية وبتنسّق الكتابة. التلات نودز كلهم ليدرز لحاجة.</p>
  <div class="facts">
    {fact(mono(f"{load_ok}/{load_total}"), "تحويل نجح تحت الضغط")}
    {fact(mono(f"{fo_ok}/{fo_total}"), "نجحوا والنود مقفولة")}
    {fact("0", "تحويل اتنفّذ مرتين")}
    {fact("مظبوط", "إجمالي الفلوس، في كل مرة")}
  </div>
  <footer class="team">
    <div class="team-h"><b>الفريق</b></div>
    <div>محمد سمير عبدالله <span class="mono">23011475</span></div>
    <div>عبدالرحمن ابراهيم دسوقي <span class="mono">23011100</span></div>
    <div>مصطفى اشرف سعد <span class="mono">23012069</span></div>
    <div>يوسف شريف محمد سمير <span class="mono">23011187</span></div>
    <div>عمرو شريف سليمان <span class="mono">23011396</span></div>
    <div>مهيمن هاني محمد <span class="mono">23011572</span></div>
  </footer>
</section>

<section class="page">
  <h2>تحويل واحد من الأول للآخر</h2>
  <p class="lede">الكلاينت بيبعت كي مع كل تحويل. أي نود ممكن تستلم الريكوست، والنودز اللي شايلة الداتا
  بيتفقوا على الكتابة قبل ما حد يتقاله إنها نجحت.</p>
  <div dir="ltr">{path_svg()}</div>
  <div class="steps">
    <h3>جوّه الترانزاكشن</h3>
    <ol>
      <li><b>الكي ده اتشاف قبل كده؟</b> رجّع التحويل المتسجل. مفيش فلوس بتتحرك.</li>
      <li><b>اقفل الحسابين</b> بترتيب الـ id، واتأكد إنهم موجودين والرصيد يكفي.</li>
      <li><b>سجّل التحويل.</b> عمود الكي {mono("UNIQUE")}: لو فيه نسخة بتسابقه، مش هتتسجل.</li>
      <li><b>حرّك الفلوس</b>، وبعدين commit عن طريق Raft.</li>
    </ol>
  </div>
  <h3>ليه السكيما مناسبة لكلاستر</h3>
  <div dir="ltr">{keyspace_svg()}</div>
  <div class="two">
    <p><b>مفاتيح UUID عشوائية.</b> لو الـ ids متسلسلة، كل insert هيروح لآخر رينج، ونود واحدة هتشيل كل
    الكتابة.</p>
    <p><b>تقسيم وتوزيع من الأول.</b> الجدول الجديد بيبقى رينج واحد ليه ليدر واحد. قبل التقسيم نود 1 كانت
    ليدر للـ 4 رينجات بتوع البنك، وبعده التلات نودز بقوا ليدرز.</p>
  </div>
</section>

<section class="page">
  <h2>3 طرق التحويل ممكن يفشل بيها</h2>
  <p class="lede">كل مشكلة ليها حل واحد في {mono("app/db.py")}، والحلول شغالين مع بعض: إعادة المحاولة آمنة
  بس عشان كل كتابة idempotent.</p>
  <div class="fail">
    <div class="fail-row">
      <div class="fail-text"><h3>تحويلين خبطوا في بعض</h3>
      <p>CockroachDB شغال serializable، فواحد منهم بيتلغي بـ {mono("40001")}. الأبلكيشن بيعيد الترانزاكشن
      كلها بعد استراحة قصيرة بتكبر كل مرة.</p>
      <p class="proof">180 تحويل من نفس الحساب في نفس اللحظة: {c2[0]}/{c2[1]} نجحوا، و{c2[2]} retry.</p></div>
      <div dir="ltr">{retry_svg()}</div>
    </div>
    <div class="fail-row">
      <div class="fail-text"><h3>الرد عمره ما وصل</h3>
      <p>الـ commit نجح بس النود ماتت قبل ما ترد. الـ retry بيلاقي الـ idempotency key وبيرجّع نفس التحويل
      بدل ما يدفع مرتين.</p>
      <p class="proof">حصلت فعلاً عند t+{rp_t}s في تيست قفل النود، والرد رجع من نود {rp_n}.</p></div>
      <div dir="ltr">{idem_svg()}</div>
    </div>
    <div class="fail-row">
      <div class="fail-text"><h3>نود واقعة</h3>
      <p>الـ connection string فيه التلات نودز بترتيب عشوائي جديد كل مرة. psycopg بيعدّي النود الواقعة،
      ولو الاتصال وقع في نص الترانزاكشن بيتعاد على نود شغالة.</p>
      <p class="proof">ونود 1 واقعة: {down[1]}/{down[0]} اتخدموا من نود 2 و 3.</p></div>
      <div dir="ltr">{failover_svg()}</div>
    </div>
  </div>
</section>

<section class="page">
  <h2>الكود: الـ failover والـ retries</h2>
  <p class="lede">كل ريكوست بيعدّي على فانكشن واحدة: بتختار نود شغالة، بتشغّل الترانزاكشن كلها، وبتبدأ من
  الأول لو حصل تعارض أو الاتصال وقع.</p>
  {snippet(DB, L_hosts, L_hosts)}
  {snippet(DB, L_dsn0, L_conn1, mark={L_dsn0 + 1})}
  {snippet(DB, L_retryable, L_retryable, mark={L_retryable})}
  {snippet(DB, r0, r1, skip=rskip, mark={L_with, L_except, L_sleep})}
  {notes_a}
</section>

<section class="page">
  <h2>الكود: تحويل بيحصل مرة واحدة بس</h2>
  <p class="lede">الـ idempotency key بيتشيك قبل أي حاجة، والداتابيز نفسها بتفرضه تاني، فالريكوست المتعاد
  عمره ما يحرّك الفلوس مرتين.</p>
  <div class="two code-two">
    {snippet(MAIN, m_req, m_req + 1, mark={m_req})}
    {snippet(SQL, s_key, s_key, mark={s_key})}
  </div>
  {snippet(DB, t0, t1, skip=tskip, mark={L_seen, L_lock, L_ins, L_race, L_move})}
  {notes_b}
</section>

<section class="page">
  <h2>قفلنا نود في نص الشغل</h2>
  <p class="lede">4 كلاينتس بيبعتوا تحويلات من غير وقفة. عند الثانية 4 قفلنا نود 1 من غير إنذار، وبعدها
  شغلناها تاني ورجعت للكلاستر.</p>
  <div dir="ltr">{timeline_svg()}</div>
  <table>
    <thead><tr><th>المرحلة</th><th>الريكوستات</th><th>نجحوا</th><th>اتخدموا من نود 1 · 2 · 3</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <p class="note"><b>اتعلمنا إيه.</b> أول مرة قفلنا نود بعد ما عملنا الكلاستر بثواني، 4 ريكوستات هنّجوا:
  11 من 75 رينج لسه ما كانش ليهم 3 نسخ. التلات نسخ بيحموك بس لما يكونوا موجودين فعلاً، فالديمو دلوقتي
  بيستنى لحد ما كل حاجة تتنسخ الأول.</p>
</section>

<section class="page">
  <h2>الضغط بيوصل لكل النودز</h2>
  <p class="lede">{load_total} تحويل من 8 كلاينتس في نفس الوقت. واحد من كل 5 بيعيد ريكوست قديم بنفس الكي،
  زي ما الكلاينت بيعمل بعد timeout.</p>
  <div class="two charts">
    <div><h3>ريكوستات نفذتها كل نود</h3><div dir="ltr">{hbars(load_nodes, "")}</div></div>
    <div><h3>رينجات كل نود ليدر ليها</h3><div dir="ltr">{hbars(leases_after, "")}</div></div>
  </div>
  <div class="facts small">
    {fact(f"{load_dups}", "إعادة إرسال، كلها رجّعت الأصل")}
    {fact(f"{load_retries}", "retry بسبب تعارض")}
    {fact(mono(f"{load_tput}/s"), f"throughput، و p50 {load_p50}ms")}
    {fact("مظبوط", "إجمالي الفلوس قبل = بعد")}
  </div>
  <h3>inserts كتير في نفس اللحظة</h3>
  <table>
    <tbody>
      <tr><td>12 thread بيعملوا حسابات</td><td class="num">{c1[0]}/{c1[1]} اتعملوا</td></tr>
      <tr><td>الكل بيسحب من حساب واحد</td><td class="num">{c2[0]}/{c2[1]} نجحوا، {c2[2]} retry</td></tr>
      <tr><td>كل الـ inserts اتبعتت تاني بنفس الكيز</td><td class="num">{c3[0]}/{c3[1]} رجّعوا الأصل، والحسابات فضلت {c3[3]}</td></tr>
    </tbody>
  </table>
  <h3>شغّله بنفسك</h3>
  <pre class="mono" dir="ltr">bash scripts/start_cluster.sh && bash scripts/init_db.sh
uvicorn app.main:app --port 8000
cd scripts && python load_test.py && python concurrent_insert_test.py && python failover_demo.py</pre>
  <p class="small-print">القياسات على لابتوب واحد شغال عليه التلات نودز والـ API والكلاينتس
  (CockroachDB v23.1.28، insecure mode). الأوتبوت الخام: {mono("results/")}. التقرير الكامل: {mono("docs/report.pdf")}.</p>
</section>

</body></html>
"""
