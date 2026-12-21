#include "PluginEditor.h"

SpaceEchoAudioProcessorEditor::SpaceEchoAudioProcessorEditor(SpaceEchoAudioProcessor& p)
    : juce::AudioProcessorEditor(&p), processor(p)
{
    // Setup sliders
    roomSizeSlider.setSliderStyle(juce::Slider::Rotary);
    roomSizeSlider.setTextBoxStyle(juce::Slider::NoTextBox, false, 0, 0);
    roomSizeSlider.setRange(0.0, 1.0, 0.01);
    roomSizeSlider.setValue(0.6);
    addAndMakeVisible(roomSizeSlider);

    dampingSlider.setSliderStyle(juce::Slider::Rotary);
    dampingSlider.setTextBoxStyle(juce::Slider::NoTextBox, false, 0, 0);
    dampingSlider.setRange(0.0, 1.0, 0.01);
    dampingSlider.setValue(0.4);
    addAndMakeVisible(dampingSlider);

    mixSlider.setSliderStyle(juce::Slider::Rotary);
    mixSlider.setTextBoxStyle(juce::Slider::NoTextBox, false, 0, 0);
    mixSlider.setRange(0.0, 1.0, 0.01);
    mixSlider.setValue(0.3);
    addAndMakeVisible(mixSlider);

    // Create attachments
    roomSizeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "roomSize", roomSizeSlider);
    dampingAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "damping", dampingSlider);
    mixAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "mix", mixSlider);

    setSize(700, 300);
}

void SpaceEchoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colours::black);

    // Title
    g.setColour(juce::Colours::white);
    g.setFont(juce::Font(48.0f, juce::Font::bold));
    g.drawText("ECHO SPACE", getLocalBounds().removeFromTop(60), juce::Justification::centred);

    // Subtitle
    g.setFont(juce::Font(14.0f, juce::Font::plain));
    auto subtitleArea = getLocalBounds().removeFromTop(85);
    g.drawText("STEREO REVERB", subtitleArea, juce::Justification::centred);

    // Label knobs
    g.setFont(juce::Font(14.0f, juce::Font::bold));
    int knobWidth = 120;
    int startX = (getWidth() - knobWidth * 3 - 60) / 2;
    int labelY = 85;

    g.drawText("ROOM SIZE", startX, labelY, knobWidth, 30, juce::Justification::centred);
    g.drawText("DAMPING", startX + knobWidth + 30, labelY, knobWidth, 30, juce::Justification::centred);
    g.drawText("MIX", startX + (knobWidth + 30) * 2, labelY, knobWidth, 30, juce::Justification::centred);

    // Values below knobs
    g.setFont(juce::Font(16.0f, juce::Font::bold));
    int valueY = 230;
    g.drawText(juce::String((int)(roomSizeSlider.getValue() * 100)) + "%", startX, valueY, knobWidth, 30, juce::Justification::centred);
    g.drawText(juce::String((int)(dampingSlider.getValue() * 100)) + "%", startX + knobWidth + 30, valueY, knobWidth, 30, juce::Justification::centred);
    g.drawText(juce::String((int)(mixSlider.getValue() * 100)) + "%", startX + (knobWidth + 30) * 2, valueY, knobWidth, 30, juce::Justification::centred);
}

void SpaceEchoAudioProcessorEditor::resized()
{
    int knobSize = 100;
    int knobWidth = 120;
    int startX = (getWidth() - knobWidth * 3 - 60) / 2;
    int knobY = 120;

    roomSizeSlider.setBounds(startX + (knobWidth - knobSize) / 2, knobY, knobSize, knobSize);
    dampingSlider.setBounds(startX + knobWidth + 30 + (knobWidth - knobSize) / 2, knobY, knobSize, knobSize);
    mixSlider.setBounds(startX + (knobWidth + 30) * 2 + (knobWidth - knobSize) / 2, knobY, knobSize, knobSize);
}
