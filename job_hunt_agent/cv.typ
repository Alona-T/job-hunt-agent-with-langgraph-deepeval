// CV layout. Edit this file to change fonts, colors and spacing.
#let cv = json(bytes(sys.inputs.cv))
#set document(title: cv.name + " - CV", author: cv.name)
#set page(paper: "us-letter", margin: (x: 1.8cm, y: 1.5cm))
#set text(font: "New Computer Modern", size: 10pt)
#set par(leading: 0.55em)
#set list(indent: 0.4em, spacing: 0.6em)

#let section(title) = {
  v(0.5em)
  block(below: 0.6em, sticky: true)[
    #text(size: 11.5pt, weight: "bold", upper(title))
    #v(-0.7em)
    #line(length: 100%, stroke: 0.5pt)
  ]
}

#align(center)[
  #text(size: 19pt, weight: "bold", cv.name) \
  #v(0.1em)
  #cv.contact
]

#section("Summary")
#cv.summary

#section("Skills")
#for (group, items) in cv.skills [
  #if group != "" [*#group:* ]#items \
]

#section("Experience")
#for role in cv.roles {
  let (title, ..rest) = role.heading
  let dates = if rest.len() > 0 { rest.pop() } else { "" }
  block(above: 0.9em, below: 0.6em, sticky: true)[
    *#title*#if rest.len() > 0 [, #rest.join(", ")] #h(1em) #h(1fr) #box(dates)
  ]
  list(..role.bullets.map(b => [#b]))
}

#for (title, lines) in cv.other {
  section(title)
  for l in lines [#l \ ]
}
